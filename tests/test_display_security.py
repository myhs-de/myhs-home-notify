"""Tests for display command boundaries and PINs, without HA installed."""
import importlib.util
import unittest
from pathlib import Path
path=Path(__file__).parents[1]/"custom_components"/"home_notify"/"display_security.py"
spec=importlib.util.spec_from_file_location("display_security",path)
d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)

class DisplaySecurityTest(unittest.TestCase):
    def test_hash_and_code(self):
        value=d.hash_pin("123456")
        self.assertNotEqual("123456",value)
        self.assertTrue(d.check_pin("123456",value))
        self.assertFalse(d.check_pin("123457",value))
        self.assertFalse(d.check_pin("１２３４５６",value))
        self.assertNotEqual(value,d.hash_pin("123456"))
    def test_rate_limit(self):
        gate=d.PinGate()
        self.assertTrue(all(gate.take(10) for _ in range(5)))
        self.assertFalse(gate.take(11))
        self.assertTrue(gate.take(311))
    def test_local_paths(self):
        for value in ("#audio","#alarm","/dashboard/room#alarm",""):
            self.assertTrue(d.valid_path(value))
        for value in ("https://example.com","//example.com","javascript:alert(1)","/\\evil","/a\n"):
            self.assertFalse(d.valid_path(value))
    def test_only_real_music_start(self):
        self.assertTrue(d.music_start("paused","playing","music"))
        self.assertFalse(d.music_start("playing","playing","music"))
        self.assertFalse(d.music_start("unavailable","playing","music"))
        self.assertFalse(d.music_start("idle","playing","video"))
        self.assertFalse(d.music_start("buffering","playing","music"))
        self.assertTrue(d.music_start("buffering","playing","music",True))
    def test_room_routing(self):
        a=["notify.mobile_app_room_a","notify.mobile_app_room_b"]
        data=[{"name":"Room A","presence":["binary_sensor.room_a"],"android_actions":[a[0]],"music_players":["media_player.a"],"music_path":"#audio"},
              {"name":"Room B","presence":["binary_sensor.room_b"],"android_actions":[a[1]],"alarm_path":"#alarm","categories":["alarm"]}]
        rooms=d.validate_rooms(data,a,{"alarm","water"})
        self.assertEqual(rooms[0]["presence"],["binary_sensor.room_a"])
        self.assertEqual(rooms[1]["android_actions"],[a[1]])
        self.assertEqual(d.choose_path(rooms[0],"music"),"#audio")
        self.assertEqual(d.choose_path(rooms[1],"modes"),"#alarm")
        self.assertEqual(d.choose_path(rooms[1],"presence"),"")
        with self.assertRaises(ValueError):d.validate_rooms([{"presence":["switch.bad"]}],a,{"alarm"})
        with self.assertRaises(ValueError):d.validate_rooms([{"android_actions":["notify.mobile_app_unknown"]}],a,{"alarm"})
        with self.assertRaises(ValueError):d.validate_rooms([{"name":"Room A"},{"name":"Room A"}],a,{"alarm"})
if __name__=="__main__":unittest.main()
