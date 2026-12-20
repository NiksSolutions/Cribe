// cribe-capture: records the microphone and the system audio as two WAV tracks.
//
//   cribe-capture --out <folder> [--microphone auto|default|<name>]
//   cribe-capture --list-microphones       print the microphones as JSON
//   cribe-capture --check                  print the state of both permissions as JSON
//   cribe-capture --request-permissions    make macOS ask for them, then print the state
//   cribe-capture --watch [--hotkey ctrl+option+cmd+R]
//                                          report which apps use the microphone, and
//                                          presses of the hotkey, until the parent ends
//   cribe-capture --calendar-now           print the calendar event under way, if any
//                                          (never asks for calendar access; --request-permissions does)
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
import AppKit
import Carbon.HIToolbox
import CoreAudio
import EventKit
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
    let calendar: String
    switch EKEventStore.authorizationStatus(for: .event) {
    case .fullAccess: calendar = "granted"
    case .notDetermined: calendar = "not asked"
    default: calendar = "denied"
    }
    return [
        "microphone": microphone, "calendar": calendar,
        "screen": CGPreflightScreenCaptureAccess() ? "granted" : "not granted",
    ]
}

if CommandLine.arguments.dropFirst().first == "--check" {
    emit("permissions", permissionState())
    exit(0)
}
if CommandLine.arguments.dropFirst().first == "--request-permissions" {
    CGRequestScreenCaptureAccess()
    AVCaptureDevice.requestAccess(for: .audio) { _ in
        // The calendar is optional: asked here, never in the middle of a start.
        EKEventStore().requestFullAccessToEvents { _, _ in
            emit("permissions", permissionState())
            exit(0)
        }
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

// MARK: - watching for calls and the hotkey

/// Bundle IDs of the processes that are taking audio from a microphone right now.
func microphoneUsers() -> [String] {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioHardwarePropertyProcessObjectList,
        mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    let system = AudioObjectID(kAudioObjectSystemObject)
    guard AudioObjectGetPropertyDataSize(system, &address, 0, nil, &size) == noErr else { return [] }
    var processes = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
    guard AudioObjectGetPropertyData(system, &address, 0, nil, &size, &processes) == noErr else { return [] }

    var users = Set<String>()
    for process in processes {
        var running: UInt32 = 0
        var runningSize = UInt32(MemoryLayout<UInt32>.size)
        address.mSelector = kAudioProcessPropertyIsRunningInput
        guard AudioObjectGetPropertyData(process, &address, 0, nil, &runningSize, &running) == noErr,
            running != 0
        else { continue }
        var bundle: Unmanaged<CFString>?
        var bundleSize = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        address.mSelector = kAudioProcessPropertyBundleID
        if AudioObjectGetPropertyData(process, &address, 0, nil, &bundleSize, &bundle) == noErr,
            let name = bundle?.takeRetainedValue() as String?, !name.isEmpty
        {
            users.insert(name)
        }
    }
    return users.sorted()
}

// Virtual key codes of the keys a hotkey may end in.
let keyCodes: [String: Int] = [
    "A": kVK_ANSI_A, "B": kVK_ANSI_B, "C": kVK_ANSI_C, "D": kVK_ANSI_D, "E": kVK_ANSI_E,
    "F": kVK_ANSI_F, "G": kVK_ANSI_G, "H": kVK_ANSI_H, "I": kVK_ANSI_I, "J": kVK_ANSI_J,
    "K": kVK_ANSI_K, "L": kVK_ANSI_L, "M": kVK_ANSI_M, "N": kVK_ANSI_N, "O": kVK_ANSI_O,
    "P": kVK_ANSI_P, "Q": kVK_ANSI_Q, "R": kVK_ANSI_R, "S": kVK_ANSI_S, "T": kVK_ANSI_T,
    "U": kVK_ANSI_U, "V": kVK_ANSI_V, "W": kVK_ANSI_W, "X": kVK_ANSI_X, "Y": kVK_ANSI_Y,
    "Z": kVK_ANSI_Z, "0": kVK_ANSI_0, "1": kVK_ANSI_1, "2": kVK_ANSI_2, "3": kVK_ANSI_3,
    "4": kVK_ANSI_4, "5": kVK_ANSI_5, "6": kVK_ANSI_6, "7": kVK_ANSI_7, "8": kVK_ANSI_8,
    "9": kVK_ANSI_9,
]
let modifierFlags: [String: Int] = [
    "ctrl": controlKey, "control": controlKey, "option": optionKey, "alt": optionKey,
    "cmd": cmdKey, "command": cmdKey, "shift": shiftKey,
]

/// A system-wide hotkey through Carbon, which needs no permission (unlike watching
/// all key presses). `spec` is like "ctrl+option+cmd+R".
func registerHotkey(_ spec: String) {
    let parts = spec.split(separator: "+").map { $0.trimmingCharacters(in: .whitespaces) }
    guard let key = parts.last.flatMap({ keyCodes[$0.uppercased()] }) else {
        emit("warning", ["message": "hotkey '\(spec)' not understood; it ends in a letter or digit"])
        return
    }
    var modifiers = 0
    for part in parts.dropLast() {
        guard let flag = modifierFlags[part.lowercased()] else {
            emit("warning", ["message": "hotkey '\(spec)': unknown modifier '\(part)'"])
            return
        }
        modifiers |= flag
    }
    var pressed = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
    InstallEventHandler(
        GetApplicationEventTarget(),
        { _, _, _ in
            emit("hotkey")
            return noErr
        }, 1, &pressed, nil, nil)
    var reference: EventHotKeyRef?
    let id = EventHotKeyID(signature: OSType(0x6372_6962), id: 1)  // 'crib'
    let status = RegisterEventHotKey(
        UInt32(key), UInt32(modifiers), id, GetApplicationEventTarget(), 0, &reference)
    if status != noErr {
        emit("warning", ["message": "hotkey '\(spec)' is taken by another app"])
    }
}

if CommandLine.arguments.dropFirst().first == "--watch" {
    let rest = Array(CommandLine.arguments.dropFirst(2))
    if let index = rest.firstIndex(of: "--hotkey"), index + 1 < rest.count, !rest[index + 1].isEmpty {
        registerHotkey(rest[index + 1])
    }
    var last: [String]?
    Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { _ in
        let users = microphoneUsers()
        if users != last {
            last = users
            emit("microphone", ["apps": users])
        }
    }.fire()
    let parent = DispatchSource.makeProcessSource(identifier: getppid(), eventMask: .exit, queue: .main)
    parent.setEventHandler { exit(0) }
    parent.resume()
    let app = NSApplication.shared  // the hotkey's events arrive through the app's event loop
    app.setActivationPolicy(.prohibited)
    app.run()
}

// MARK: - the calendar

/// The event under way now (not all-day); the one that started last if several are.
func currentEvent(_ store: EKEventStore) -> EKEvent? {
    let now = Date()
    let soon = now.addingTimeInterval(5 * 60)  // a meeting may be started a little early
    let predicate = store.predicateForEvents(withStart: now.addingTimeInterval(-12 * 3600), end: soon, calendars: nil)
    return store.events(matching: predicate)
        .filter { !$0.isAllDay && $0.startDate <= soon && $0.endDate > now }
        .max { $0.startDate < $1.startDate }
}

if CommandLine.arguments.dropFirst().first == "--calendar-now" {
    // Never asks: a question here would hold up the start of a recording.
    guard EKEventStore.authorizationStatus(for: .event) == .fullAccess else {
        emit("calendar", ["access": "not granted"])
        exit(0)
    }
    let store = EKEventStore()
    var fields: [String: Any] = ["access": "granted"]
    if let event = currentEvent(store) {
        fields["title"] = event.title ?? ""
        fields["attendees"] = (event.attendees ?? []).compactMap { person -> String? in
            if let name = person.name, !name.isEmpty { return name }
            let address = person.url.absoluteString
            return address.hasPrefix("mailto:") ? String(address.dropFirst(7)) : nil
        }
    }
    emit("calendar", fields)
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
