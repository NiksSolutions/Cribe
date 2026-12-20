"""Writes the window's page with a stand-in for the Python side, to look at it in a browser.

    .venv/bin/python tools/preview_window.py /tmp/preview/index.html
    (cd /tmp/preview && python3 -m http.server 8765 --bind 127.0.0.1)

Settings and setup state are this Mac's real ones; the meetings are invented.
`?state=recording` (or processing, starting, off) in the address picks the recorder's state.
"""

import json
import sys
from pathlib import Path

from cribe.config import Config
from cribe.window_api import PAGE, WindowApi

STAND_IN = """<script>
const SETUP = %(setup)s, SETTINGS = %(settings)s;
const STATE = new URLSearchParams(location.search).get("state") || "idle";
const MEETINGS = [
  {file: "a.md", date: "15.12.2026", start: "14:00", duration_min: 52, warnings: [], unnamed: 2,
   title: "Steering Committee", has_audio: true,
   speakers: ["Kim Muster", "Anna Meier", "Speaker 1", "Speaker 2"]},
  {file: "b.md", date: "14.12.2026", start: "09:30", duration_min: 28, warnings: [], unnamed: 0,
   speakers: ["Kim Muster", "Anna Meier"]},
  {file: "c.md", date: "11.12.2026", start: "11:00", duration_min: 61, unnamed: 0,
   warnings: ["speakers not separated"], speakers: ["Kim Muster", "Speaker 1"]}];
const TURNS = [
  ["00:00:04", "Kim Muster", "Guten Tag zusammen, danke dass ihr Zeit habt. Wir gehen heute das Schema durch."],
  ["00:00:12", "Anna Meier", "Hallo, ja gern. Ich hab das Schema aus dem Datenkatalog mitgebracht."],
  ["00:00:31", "Speaker 1", "Kurze Frage dazu, is that the final version oder ändert sich noch etwas?"],
  ["00:00:44", "Anna Meier", "Die Tabellen sind stabil. Nur die Spalte für das Lieferdatum bekommt einen neuen Namen."],
  ["00:01:02", "Speaker 2", "In Ordnung. Dann schicke ich Ihnen bis Freitag die Testdaten."],
  ["00:01:15", "Kim Muster", "Einverstanden. Ich trage das als Aufgabe ein."],
].map(([time, speaker, text]) => ({time, speaker, text}));
const status = () => ({app_running: STATE !== "off", state: STATE, seconds: 754, error: null, notice: null,
  progress: STATE === "processing" ? "Transcribing the other participants (2 of 3)" : "",
  left_over: [], last_transcript: null, settings_pending: false});
const meeting = (file) => { const m = MEETINGS.find((x) => x.file === file); return {...m, me: "Kim Muster",
  title: m.title || "", has_audio: !!m.has_audio, turns: TURNS.filter((t) => m.speakers.includes(t.speaker)),
  unnamed_speakers: m.unnamed ? [
    {label: "Speaker 1", sample: TURNS[2].text, candidate: "", has_clip: true},
    {label: "Speaker 2", sample: TURNS[4].text, candidate: "Ben Roth", has_clip: true}] : []}; };
window.pywebview = {api: new Proxy({
  meetings: async () => MEETINGS, meeting: async (file) => meeting(file), status: async () => status(),
  voices: async () => ["Anna Meier", "Ben Roth"], settings: async () => SETTINGS, setup: async () => SETUP,
  save_settings: async () => ({ok: true, app_running: true, applied: true}), clip: async () => "",
}, {get: (known, name) => known[name] || (async () => status())})};
window.addEventListener("load", () => window.dispatchEvent(new Event("pywebviewready")));
</script>
"""


def main(target: Path) -> None:
    api = WindowApi(Config(user_name="Kim Muster"), Path("/nonexistent/config.toml"))
    home = str(Path.home())
    data = {
        name: json.dumps(value).replace(home, "~")
        for name, value in (("setup", api.setup()), ("settings", api.settings()))
    }
    page = PAGE.read_text(encoding="utf-8")
    marker = '<script>\n"use strict";'
    assert marker in page
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page.replace(marker, STAND_IN % data + marker, 1), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
