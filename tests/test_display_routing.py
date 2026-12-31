"""Use small HA doubles to test display-room routing and incident priority."""
import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parents[1]/"custom_components"/"home_notify"
NAME="hn_display_test"
package=types.ModuleType(NAME);package.__path__=[str(ROOT)];sys.modules[NAME]=package
for name, attrs in {
    "const":{"DOMAIN":"home_notify"},
    "rules":{"CRITICAL":{"alarm","water"},"UNKNOWN":{"unknown","unavailable"}},
    "custom_audio":{"sound_kind":lambda e:"firealarm" if e.category=="alarm" and e.image=="smoke" else e.category},
}.items():
    mod=types.ModuleType(NAME+"."+name);mod.__dict__.update(attrs);sys.modules[mod.__name__]=mod
def load(name):
    spec=importlib.util.spec_from_file_location(NAME+"."+name,ROOT/(name+".py"))
    mod=importlib.util.module_from_spec(spec);sys.modules[mod.__name__]=mod;spec.loader.exec_module(mod);return mod
d=load("displays")
Simple=types.SimpleNamespace

class HubTest(unittest.TestCase):
    def test_alarm_blocks_music_and_stale_ack(self):
        record={"incident":"a","event":{"category":"alarm"}}
        profile=Simple(entry=Simple(entry_id="p"),records={"alarm:x":record})
        hass=Simple(data={"home_notify":{"p":profile}})
        hub=d.DisplayHub(hass)
        critical={"profile":"p","critical":True,"event_id":"alarm:x","incident":"a","action":"open","path":"#alarm"}
        hub.publish("b",critical)
        hub.publish("b",{"profile":"p","critical":False,"action":"open","path":"#audio"})
        self.assertEqual(hub.current["b"]["path"],"#alarm")
        record["ack"]=True
        self.assertFalse(hub.critical_pending("b"))
        hub.publish("b",{"profile":"p","critical":False,"action":"open","path":"#audio"})
        self.assertEqual(hub.current["b"]["path"],"#audio")
        record["incident"]="b"
        self.assertFalse(hub.is_current(critical))

class RoutingTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_selected_room_presence_and_music(self):
        class Profile(d.Displays):
            settings={"display_enabled":True}
            display_music_buffer={}
            calls=[]
            def display_routes(self):
                return [
                    {"name":"a","presence":["binary_sensor.a"],"music_players":["media_player.a"],"browser_ids":[]},
                    {"name":"b","presence":["binary_sensor.b"],"music_players":["media_player.b"],"browser_ids":[]},
                ]
            def display_spawn(self,coro):self.tasks.append(asyncio.create_task(coro))
            async def display_presence(self,room):self.calls.append(("presence",room["name"]))
            async def display_music(self,room,entity,changed):self.calls.append(("music",room["name"]))
        p=Profile();p.tasks=[];p.hass=Simple(data={d.HUB:Simple()})
        def state(e,s):return Simple(entity_id=e,state=s,attributes={"media_content_type":"music"},last_changed=1)
        p.display_state(state("binary_sensor.a","off"),state("binary_sensor.a","on"))
        p.display_state(state("media_player.b","idle"),state("media_player.b","playing"))
        p.display_state(state("media_player.a","playing"),state("media_player.a","buffering"))
        p.display_state(state("media_player.a","buffering"),state("media_player.a","playing"))
        await asyncio.gather(*p.tasks)
        self.assertEqual(p.calls,[("presence","a"),("music","b")])
    async def test_wakeup_push_is_cleared_by_own_tag(self):
        class Profile(d.Displays):
            settings={"display_android_foreground":False,"display_music_ios_push":False}
            def display_allowed(self,*args):return True
            async def call(self,domain,name,data):self.calls.append((domain,name,data))
        profile=Profile();profile.calls=[]
        profile.hass=Simple(data={d.HUB:Simple()},services=Simple(has_service=lambda *a:True))
        route={"browser_ids":[],"android_actions":[],"legacy_actions":["notify.mobile_app_pad"],
               "kiosk_actions":["notify.mobile_app_kiosk"],"screen_switches":[],"ios_actions":[],"default_path":""}
        async def no_wait(seconds):self.assertEqual(seconds,2)
        with patch.object(d.asyncio,"sleep",no_wait):
            await profile.display_wake(route,"presence")
        wake=[v for _,name,v in profile.calls if name=="mobile_app_pad"]
        self.assertEqual(len(wake),2)
        self.assertEqual(wake[0]["message"],"Wakeup Screen")
        self.assertEqual(wake[1]["message"],"clear_notification")
        self.assertEqual(wake[0]["data"]["tag"],wake[1]["data"]["tag"])
        self.assertTrue(wake[0]["data"]["tag"].startswith("hn_wake_"))
        self.assertIn(("notify","mobile_app_kiosk",{"message":"kiosk_hide_screensaver"}),profile.calls)
if __name__=="__main__":unittest.main()
