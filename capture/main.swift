// cribe-capture: records the microphone and the system audio as two WAV tracks.
//
//   cribe-capture --out <folder> [--microphone auto|default|<name>]
//   cribe-capture --list-microphones       print the microphones as JSON
//   cribe-capture --check                  print the state of both permissions as JSON
//   cribe-capture --request-permissions    make macOS ask for them, then print the state
//
// Writes <folder>/mic.wav and <folder>/system.wav (16 kHz, mono, 16 bit) until it
// receives SIGINT or SIGTERM, or until the process that started it ends. Both files share one time line: a position in the
// file is a time since the start, and gaps in the audio are filled with silence.
// Audio is appended as it arrives and synced to disk every few seconds, so a
// killed helper loses at most those seconds; the WAV header is completed on a
// clean stop.
//
// stdout: one JSON object per line ({"event": "started", ...}).
// Exit codes: 0 stopped cleanly, 1 other failure, 2 bad arguments,
//             3 no screen/system-audio permission, 4 no microphone permission.

import AVFoundation
import CoreGraphics
import CoreMedia
import Foundation
import ScreenCaptureKit

let sampleRate = 16_000.0
let syncInterval = 5.0  // seconds between syncs to disk
let gapTolerance = 0.1  // seconds a track may lag before silence is filled in

func emit(_ event: String, _ fields: [String: Any] = [:]) {
    var object = fields
    object["event"] = event
    if let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]),
        let line = String(data: data, encoding: .utf8)
    {
        print(line)
        fflush(stdout)
    }
}

func fail(_ code: Int32, _ message: String) -> Never {
    FileHandle.standardError.write(Data("cribe-capture: \(message)\n".utf8))
    exit(code)
}

/// One track: converts incoming audio to 16 kHz mono and appends it to a WAV file.
final class TrackWriter {
    private let handle: FileHandle
    private let output = AVAudioFormat(
        commonFormat: .pcmFormatInt16, sampleRate: sampleRate, channels: 1, interleaved: true)!
    private var converter: AVAudioConverter?
    private var framesWritten: Int64 = 0
    private var lastSync = Date()
    // Maps the track's own clock to seconds since the recording started.
    private var firstTimestamp: Double?
    private var firstOffset = 0.0

    init(url: URL) throws {
        FileManager.default.createFile(atPath: url.path, contents: nil)
        handle = try FileHandle(forWritingTo: url)
        handle.write(header(dataBytes: 0))
    }

    private func header(dataBytes: UInt32) -> Data {
        var data = Data()
        func put<T: FixedWidthInteger>(_ value: T) {
            withUnsafeBytes(of: value.littleEndian) { data.append(contentsOf: $0) }
        }
        data.append(contentsOf: Array("RIFF".utf8))
        put(UInt32(36) + dataBytes)
        data.append(contentsOf: Array("WAVEfmt ".utf8))
        put(UInt32(16))  // size of the format block
        put(UInt16(1))  // PCM
        put(UInt16(1))  // channels
        put(UInt32(sampleRate))
        put(UInt32(sampleRate) * 2)  // bytes per second
        put(UInt16(2))  // bytes per frame
        put(UInt16(16))  // bits per sample
        data.append(contentsOf: Array("data".utf8))
        put(dataBytes)
        return data
    }

    func append(_ sample: CMSampleBuffer, secondsSinceStart: Double) {
        guard sample.isValid, sample.numSamples > 0,
            let description = sample.formatDescription?.audioStreamBasicDescription
        else { return }
        var streamDescription = description
        guard let input = AVAudioFormat(streamDescription: &streamDescription) else { return }

        let timestamp = sample.presentationTimeStamp.seconds
        if firstTimestamp == nil {
            firstTimestamp = timestamp
            firstOffset = max(0, secondsSinceStart)
        }
        let position = firstOffset + (timestamp - firstTimestamp!)
        let expected = Int64(position * sampleRate)
        if expected - framesWritten > Int64(gapTolerance * sampleRate) {
            writeSilence(frames: expected - framesWritten)
        }

        if converter == nil || converter!.inputFormat != input {
            converter = AVAudioConverter(from: input, to: output)
        }
        guard let converter else { return }

        try? sample.withAudioBufferList { list, _ in
            guard
                let source = AVAudioPCMBuffer(pcmFormat: input, bufferListNoCopy: list.unsafePointer)
            else { return }
            let capacity = AVAudioFrameCount(
                Double(source.frameLength) * sampleRate / input.sampleRate + 64)
            guard let target = AVAudioPCMBuffer(pcmFormat: output, frameCapacity: capacity)
            else { return }
            var consumed = false
            var error: NSError?
            converter.convert(to: target, error: &error) { _, status in
                if consumed {
                    status.pointee = .noDataNow
                    return nil
                }
                consumed = true
                status.pointee = .haveData
                return source
            }
            guard error == nil, target.frameLength > 0, let samples = target.int16ChannelData
            else { return }
            handle.write(Data(bytes: samples[0], count: Int(target.frameLength) * 2))
            framesWritten += Int64(target.frameLength)
        }

        if Date().timeIntervalSince(lastSync) > syncInterval {
            try? handle.synchronize()
            lastSync = Date()
        }
    }

    private func writeSilence(frames: Int64) {
        var remaining = frames
        let block = Data(count: Int(sampleRate) * 2)  // one second
        while remaining > 0 {
            let count = min(remaining, Int64(sampleRate))
            handle.write(block.prefix(Int(count) * 2))
            remaining -= count
        }
        framesWritten += frames
    }

    /// Brings the track to the given length, then completes the WAV header.
    func finish(secondsSinceStart: Double) {
        let expected = Int64(secondsSinceStart * sampleRate)
        if expected > framesWritten { writeSilence(frames: expected - framesWritten) }
        let bytes = UInt32(clamping: framesWritten * 2)
        try? handle.seek(toOffset: 0)
        handle.write(header(dataBytes: bytes))
        try? handle.synchronize()
        try? handle.close()
    }
}

final class Recorder: NSObject, SCStreamOutput, SCStreamDelegate {
    private let queue = DispatchQueue(label: "cribe.capture")
    private let mic: TrackWriter
    private let system: TrackWriter
    private var stream: SCStream?
    private var startedAt = Date()
    private var stopping = false

    init(folder: URL) throws {
        mic = try TrackWriter(url: folder.appendingPathComponent("mic.wav"))
        system = try TrackWriter(url: folder.appendingPathComponent("system.wav"))
    }

    func start(microphone: AVCaptureDevice?) async throws {
        emit("waiting", ["for": "screen and system audio permission"])
        let content = try await SCShareableContent.excludingDesktopWindows(
            false, onScreenWindowsOnly: false)
        guard let display = content.displays.first else {
            fail(1, "no display found to capture system audio from")
        }
        let filter = SCContentFilter(
            display: display, excludingApplications: [], exceptingWindows: [])

        let configuration = SCStreamConfiguration()
        configuration.capturesAudio = true
        configuration.excludesCurrentProcessAudio = true
        configuration.sampleRate = 48_000
        configuration.channelCount = 1
        configuration.captureMicrophone = true
        if let microphone {
            configuration.microphoneCaptureDeviceID = microphone.uniqueID
        }
        // Video cannot be switched off; keep it as cheap as possible.
        configuration.width = 2
        configuration.height = 2
        configuration.minimumFrameInterval = CMTime(value: 1, timescale: 1)

        let stream = SCStream(filter: filter, configuration: configuration, delegate: self)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
        try stream.addStreamOutput(self, type: .microphone, sampleHandlerQueue: queue)
        startedAt = Date()
        try await stream.startCapture()
        self.stream = stream
        let used = microphone ?? AVCaptureDevice.default(for: .audio)
        emit(
            "started",
            [
                "time": ISO8601DateFormatter().string(from: startedAt),
                "microphone": used?.localizedName ?? "",
            ])
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer,
                of type: SCStreamOutputType) {
        guard !stopping else { return }
        let elapsed = Date().timeIntervalSince(startedAt)
        switch type {
        case .audio: system.append(sample, secondsSinceStart: elapsed)
        case .microphone: mic.append(sample, secondsSinceStart: elapsed)
        default: break
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        finish()
        fail(1, "capture stopped: \(error.localizedDescription)")
    }

    private func finish() {
        queue.sync {
            guard !stopping else { return }
            stopping = true
            let elapsed = Date().timeIntervalSince(startedAt)
            mic.finish(secondsSinceStart: elapsed)
            system.finish(secondsSinceStart: elapsed)
        }
    }

    func stop() async {
        try? await stream?.stopCapture()
        finish()
        emit("stopped")
    }
}

// MARK: - main

func permissionState() -> [String: Any] {
    let microphone: String
    switch AVCaptureDevice.authorizationStatus(for: .audio) {
    case .authorized: microphone = "granted"
    case .notDetermined: microphone = "not asked"
    default: microphone = "denied"
    }
    return ["microphone": microphone, "screen": CGPreflightScreenCaptureAccess() ? "granted" : "not granted"]
}

if CommandLine.arguments.dropFirst().first == "--check" {
    emit("permissions", permissionState())
    exit(0)
}
if CommandLine.arguments.dropFirst().first == "--request-permissions" {
    CGRequestScreenCaptureAccess()
    AVCaptureDevice.requestAccess(for: .audio) { _ in
        emit("permissions", permissionState())
        exit(0)
    }
    dispatchMain()
}

// MARK: - microphones

// Transport types of audio devices, as four-character codes.
let bluetoothTransports: Set<Int32> = [0x626C_7565, 0x626C_6561]  // 'blue', 'blea'
let builtInTransport: Int32 = 0x626C_746E  // 'bltn'

func microphones() -> [AVCaptureDevice] {
    AVCaptureDevice.DiscoverySession(
        deviceTypes: [.microphone, .external], mediaType: .audio, position: .unspecified
    ).devices
}

/// The microphone to record, or nil for the system's default.
///
/// "auto" avoids a Bluetooth microphone: using one switches the headphones to
/// their low-quality call mode, and everything the user hears turns muffled.
func chooseMicrophone(_ setting: String) -> AVCaptureDevice? {
    switch setting {
    case "default":
        return nil
    case "auto":
        guard let usual = AVCaptureDevice.default(for: .audio),
            bluetoothTransports.contains(usual.transportType)
        else { return nil }
        return microphones().first { $0.transportType == builtInTransport }
    default:
        if let named = microphones().first(where: { $0.localizedName == setting }) {
            return named
        }
        emit("warning", ["message": "microphone '\(setting)' not found, using the system's default"])
        return nil
    }
}

if CommandLine.arguments.dropFirst().first == "--list-microphones" {
    let usual = AVCaptureDevice.default(for: .audio)?.uniqueID
    emit(
        "microphones",
        [
            "devices": microphones().map {
                [
                    "name": $0.localizedName,
                    "bluetooth": bluetoothTransports.contains($0.transportType),
                    "default": $0.uniqueID == usual,
                ] as [String: Any]
            }
        ])
    exit(0)
}

let usage = "usage: cribe-capture --out <folder> [--microphone auto|default|<name>]"
var folder: URL?
var microphoneSetting = "auto"
var arguments = CommandLine.arguments.dropFirst().makeIterator()
while let argument = arguments.next() {
    if argument == "--out", let value = arguments.next() {
        folder = URL(fileURLWithPath: value, isDirectory: true)
    } else if argument == "--microphone", let value = arguments.next() {
        microphoneSetting = value
    } else {
        fail(2, usage)
    }
}
guard let folder else { fail(2, usage) }
try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)

// Stop on SIGINT and SIGTERM. The default handlers would kill the process before
// the WAV headers are complete, so the signals are handled on the main queue instead.
var recorder: Recorder?
var signalSources: [DispatchSourceSignal] = []
for number in [SIGINT, SIGTERM] {
    signal(number, SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal: number, queue: .main)
    source.setEventHandler {
        Task {
            await recorder?.stop()
            exit(0)
        }
    }
    source.resume()
    signalSources.append(source)
}

// Never record without the app that started the helper: stop when the parent ends.
let parent = DispatchSource.makeProcessSource(identifier: getppid(), eventMask: .exit, queue: .main)
parent.setEventHandler {
    Task {
        await recorder?.stop()
        exit(0)
    }
}
parent.resume()

Task {
    switch AVCaptureDevice.authorizationStatus(for: .audio) {
    case .authorized: break
    case .notDetermined:
        emit("waiting", ["for": "microphone permission"])
        if await !AVCaptureDevice.requestAccess(for: .audio) {
            fail(4, "microphone permission was not granted")
        }
    default:
        fail(4, "microphone permission is missing (System Settings > Privacy & Security > Microphone)")
    }

    do {
        let starting = try Recorder(folder: folder)
        try await starting.start(microphone: chooseMicrophone(microphoneSetting))
        recorder = starting
    } catch let error as NSError
        where error.domain == SCStreamErrorDomain
        && error.code == SCStreamError.userDeclined.rawValue
    {
        fail(
            3,
            "screen and system audio recording permission is missing "
                + "(System Settings > Privacy & Security > Screen & System Audio Recording)")
    } catch let error as NSError
        where error.domain == SCStreamErrorDomain
        && error.code == SCStreamError.failedToStartMicrophoneCapture.rawValue
    {
        fail(4, "the microphone could not be started: \(error.localizedDescription)")
    } catch {
        fail(1, "could not start: \(error.localizedDescription)")
    }
}

dispatchMain()
