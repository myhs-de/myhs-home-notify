"""Small tests independent of a Home Assistant runtime."""
import importlib.util
from pathlib import Path
import unittest
from types import SimpleNamespace
from tempfile import TemporaryDirectory

ROOT = Path(__file__).parents[1] / "custom_components" / "home_notify"
def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
calls = load("call_history")
audio = load("custom_audio")
class TelephoneTest(unittest.TestCase):
    def test_incoming_answered(self):
        h,a,r = calls.transition([],None,"idle","ringing",{"from_name":"Test"},"1")
        self.assertEqual(r["caller"],"Test")
        h,a,r = calls.transition(h,a,"ringing","talking",{},"2")
        h,a,r = calls.transition(h,a,"talking","idle",{},"3")
        self.assertEqual(len(h),1)
        self.assertEqual(h[0]["status"],"Beendet")
        self.assertIsNone(a)
    def test_missed_and_number_opt_in(self):
        h,a,_ = calls.transition([],None,"idle","ringing",{"from":"+497110000000"},"1")
        self.assertNotIn("number",h[0])
        self.assertIn("Stuttgart",h[0]["caller"])
        h,a,_ = calls.transition(h,a,"ringing","idle",{},"2")
        self.assertEqual(h[0]["status"],"Verpasst")
        h,a,_ = calls.transition(h,a,"idle","dialing",{"to":"0123456"},"3",True)
        self.assertEqual(h[-1]["number"],"0123456")
    def test_no_replay_after_unavailable(self):
        h,a,r = calls.transition([],None,"unavailable","ringing",{},"1")
        self.assertEqual(h,[])
        self.assertIsNone(r)
    def test_bounded_history(self):
        h,a=[],None
        for n in range(25):
            h,a,_ = calls.transition(h,a,"idle","ringing",{},str(n))
            h,a,_ = calls.transition(h,a,"ringing","idle",{},str(n)+"end")
        self.assertEqual(len(h),20)
class AudioTest(unittest.TestCase):
    def test_distinct_critical_audio(self):
        self.assertEqual(audio.sound_kind(SimpleNamespace(category="alarm",image="smoke")),"firealarm")
        self.assertEqual(audio.sound_kind(SimpleNamespace(category="alarm",image="")),"alarm")
        self.assertEqual(audio.sound_kind(SimpleNamespace(category="wake_alarm",image="timer_done")),"wake_alarm")
    def test_sound_or_text(self):
        settings={"alarm_audio_enabled":True,"alarm_audio_file":"alarm.wav","firealarm_audio_enabled":False,"firealarm_audio_file":"fire.wav"}
        self.assertEqual(audio.audio_reference(settings,"alarm"),"alarm.wav")
        self.assertEqual(audio.audio_reference(settings,"firealarm"),"")
if __name__ == "__main__":
    unittest.main()
