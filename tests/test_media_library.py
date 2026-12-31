"""Media library, unlimited audio length, output test menu coverage."""
import ast
import asyncio
from contextlib import asynccontextmanager
import importlib.util
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
import wave

ROOT = Path(__file__).parents[1] / "custom_components" / "home_notify"
spec = importlib.util.spec_from_file_location("hn_media_library", ROOT / "custom_audio.py")
audio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audio)

def wav_file(path, seconds):
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(1)
        stream.setframerate(1000)
        stream.writeframes(b"\x80" * (1000 * seconds))

class LibrarySelectionTest(unittest.TestCase):
    def test_long_media_file_is_not_truncated_or_copied(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Alarm lang.wav"
            wav_file(path, 721)
            identifier = audio.LOCAL_MEDIA + "local/Alarm lang.wav"
            selected = audio.library_audio({"local": folder}, "alarm", {"media_content_id": identifier, "media_content_type": "audio/wav"})
            self.assertEqual(selected["alarm_audio_seconds"], 721)
            self.assertEqual(selected["alarm_audio_file"], identifier)
            self.assertEqual(selected["alarm_audio_media"]["media_content_id"], identifier)
            self.assertTrue(selected["alarm_audio_enabled"])
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_media_browser_can_open_with_a_saved_file(self):
        # HA's media browser stays blank when navigateIds is an empty list.
        fresh = audio.media_selection(audio.LOCAL_MEDIA + "local/a.wav", "a.wav", "audio/wav")
        self.assertNotIn("navigateIds", fresh["metadata"])
        old = {**fresh, "metadata": {**fresh["metadata"], "navigateIds": []}}
        self.assertEqual(audio.browsable_selection(old), fresh)
        picked = {**fresh, "metadata": {"title": "a.wav", "navigateIds": [{}, {"media_content_id": "x"}]}}
        self.assertEqual(audio.browsable_selection(picked), picked)
        self.assertEqual(audio.browsable_selection(""), "")

    def test_invalid_media_and_path_escape(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as other:
            file = Path(other) / "external.wav"
            wav_file(file, 1)
            (Path(folder) / "link.wav").symlink_to(file)
            (Path(folder) / "wrong.wav").write_text("not media")
            for identifier in ("https://example.com/alarm.mp3", "media-source://radio_browser/station",
                               audio.LOCAL_MEDIA + "local/../external.wav", audio.LOCAL_MEDIA + "local/link.wav",
                               audio.LOCAL_MEDIA + "local/wrong.wav", audio.LOCAL_MEDIA + "local/missing.mp3"):
                with self.subTest(identifier=identifier), self.assertRaises((ValueError, FileNotFoundError)):
                    audio.library_audio({"local": folder}, "alarm", {"media_content_id": identifier})

    def test_upload_temp_name_without_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "upload"
            wav_file(file, 390)
            ext, seconds = audio.audio_details(file)
            self.assertEqual((ext, seconds), (".wav", 390))

class MenuCoverageTest(unittest.TestCase):
    def test_every_topic_has_a_sample_and_every_visible_test_has_a_handler(self):
        def tree(name): return ast.parse((ROOT / name).read_text())
        def value(t, name):
            return next(n.value for n in t.body if isinstance(n, ast.Assign) and any(isinstance(v, ast.Name) and v.id == name for v in n.targets))
        topics = ast.literal_eval(value(tree("topics.py"), "TOPIC_GROUPS"))
        kinds = ast.literal_eval(value(tree("const.py"), "TEST_KINDS"))
        samples = value(tree("manager.py"), "SAMPLES")
        sample_keys = {ast.literal_eval(k) for k in samples.keys}
        aliases = {"manual":"message", "process_running":"processes", "process_done":"finished", "weather":"frost"}
        for group in topics.values():
            for kind in group:
                self.assertIn(aliases.get(kind, kind), sample_keys)
        direct = {k for k in kinds if k.startswith(("sound_", "display_"))} | {"window_light", "call_history"}
        self.assertEqual(set(kinds), sample_keys | direct)
        self.assertTrue({"sound_"+c for c in audio.AUDIO_CATEGORIES} <= direct)

class AnnouncementPriorityTest(unittest.IsolatedAsyncioTestCase):
    async def test_real_critical_can_start_while_normal_audio_waits(self):
        # Extract the two pure scheduling methods; no HA runtime needed.
        tree=ast.parse((ROOT / "signals.py").read_text())
        cls=next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name=="Signals")
        methods=[n for n in cls.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in {"is_real_critical","announcement_slot"}]
        test_cls=ast.ClassDef(name="Fixture",bases=[],keywords=[],body=methods,decorator_list=[])
        module=ast.fix_missing_locations(ast.Module(body=[test_cls],type_ignores=[]))
        env={"CRITICAL":{"alarm","water"},"asynccontextmanager":asynccontextmanager}
        exec(compile(module,"signals.py","exec"),env)
        p=env["Fixture"]()
        p.speak_lock=asyncio.Lock()
        p.critical_audio_active=0
        p.critical_audio_idle=asyncio.Event()
        p.critical_audio_idle.set()
        async with p.announcement_slot(SimpleNamespace(category="manual",key="manual:normal")):
            async with p.announcement_slot(SimpleNamespace(category="alarm",key="alarm:real")):
                self.assertEqual(p.critical_audio_active,1)
                self.assertFalse(p.critical_audio_idle.is_set())
            self.assertTrue(p.critical_audio_idle.is_set())

if __name__ == "__main__":
    unittest.main()
