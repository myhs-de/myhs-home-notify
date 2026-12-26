"""Isolated rules and lifecycle tests; no Home Assistant installation needed."""
import asyncio
from datetime import datetime, timedelta, timezone
import importlib
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "home_notify"
package = types.ModuleType("home_notify_test")
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
rules = importlib.import_module("home_notify_test.rules")
const = importlib.import_module("home_notify_test.const")

def fake(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m

class Store:
    def __init__(self, *_args):
        self.data = {}
    async def async_load(self):
        return self.data
    async def async_save(self, data):
        import copy
        self.data = copy.deepcopy(data)

fake("homeassistant")
fake("homeassistant.core", callback=lambda f: f)
fake("homeassistant.helpers")
fake("homeassistant.helpers.event", async_track_time_interval=lambda *args: lambda: None)
fake("homeassistant.helpers.storage", Store=Store)
fake("homeassistant.helpers.dispatcher", async_dispatcher_send=lambda *a: None)
fake("homeassistant.util", dt=types.SimpleNamespace(
    utcnow=lambda: datetime.now(timezone.utc), now=lambda: datetime.now(timezone.utc)))
manager = importlib.import_module("home_notify_test.manager")

NOW = datetime.now(timezone.utc)
def state(eid, value, age=0, **attrs):
    return types.SimpleNamespace(entity_id=eid, state=value, attributes=attrs,
                                 last_changed=NOW-timedelta(seconds=age))
def defaults(**kwargs):
    return {**const.DEFAULTS, **kwargs}

class RulesTests(unittest.TestCase):
    def test_dynamic_updates_and_version(self):
        for eid in ["update.some_existing", "update.brand_new"]:
            e = rules.classify(state(eid, "on", latest_version="2", installed_version="1"), defaults(), NOW)
            self.assertIn("updates:"+eid, e)
            self.assertIn("Verfügbar: 2", e["updates:"+eid].message)
        self.assertEqual(rules.classify(state("update.brand_new", "off"), defaults(), NOW), {})
    def test_independent_windows_and_delay(self):
        for eid in ["binary_sensor.window_1","binary_sensor.window_2"]:
            s = state(eid, "on", age=650, device_class="window")
            self.assertIn("windows:"+eid, rules.classify(s, defaults(), NOW))
        s = state("binary_sensor.window_1", "on", age=20, device_class="window")
        self.assertIsNone(rules.classify(s, defaults(), NOW)["windows:binary_sensor.window_1"])
    def test_unknown_not_cleared(self):
        s = state("update.test","unavailable")
        self.assertIsNone(rules.classify(s, defaults(), NOW)["updates:update.test"])
    def test_battery_and_water(self):
        s = state("sensor.battery","12",device_class="battery")
        self.assertIn("Batteriestand: 12 %", rules.classify(s,defaults(),NOW)["battery:sensor.battery"].message)
        s = state("binary_sensor.leak","on",device_class="moisture")
        self.assertIn("water:binary_sensor.leak", rules.classify(s,defaults(),NOW))
    def test_selected_offline_only(self):
        s = state("sensor.nas","unavailable",age=500)
        settings=defaults(categories=["offline"],offline_entities=["sensor.nas"])
        self.assertIn("offline:sensor.nas",rules.classify(s,settings,NOW))
        self.assertEqual(rules.classify(s,defaults(),NOW),{})
    def test_timer_and_update_progress(self):
        s=state("timer.laundry","active",finishes_at=(NOW+timedelta(minutes=20)).isoformat())
        e=rules.classify(s,defaults(),NOW)["processes:timer.laundry"]
        self.assertTrue(e.live["chronometer"])
        s=state("update.core","on",in_progress=True,update_percentage=33)
        self.assertEqual(rules.classify(s,defaults(),NOW)["processes:update.core"].live["progress"],33)
    def test_category_disabled(self):
        self.assertEqual(rules.classify(state("update.x","on"),defaults(categories=[]),NOW),{})
    def test_stable_and_separate_tags(self):
        a=rules.tag("profile1","windows:binary_sensor.a")
        self.assertEqual(a,rules.tag("profile1","windows:binary_sensor.a"))
        self.assertNotEqual(a,rules.tag("profile2","windows:binary_sensor.a"))
        self.assertNotEqual(a,rules.tag("profile1","windows:binary_sensor.b"))
        self.assertNotEqual(a,rules.tag("profile1","windows:binary_sensor.a",True))
        self.assertLessEqual(len(a),64)

class Services:
    def __init__(self):
        self.calls=[]
        self.unavailable=set()
    def has_service(self, domain, service):
        return service not in self.unavailable
    async def async_call(self,domain,service,data,blocking):
        self.calls.append((domain,service,data))
class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def profile(self, name="max", actions=None):
        services=Services()
        h=types.SimpleNamespace(services=services)
        e=types.SimpleNamespace(entry_id=name,title=name,data={
            "person":"person."+name,"actions":actions or ["notify.mobile_app_iphone_"+name]},options={})
        return manager.Profile(h,e),services
    async def test_replace_duplicate_clear(self):
        p,s=self.profile()
        event=rules.Event("updates:update.a","updates","Update","1 -> 2")
        await p.reconcile(event.key,event)
        await p.reconcile(event.key,event)
        self.assertEqual(len(s.calls),1)
        updated=rules.Event(event.key,event.category,event.title,"1 -> 3")
        await p.reconcile(event.key,updated)
        self.assertEqual(s.calls[0][2]["data"]["tag"],s.calls[1][2]["data"]["tag"])
        await p.reconcile(event.key,None)
        self.assertEqual(s.calls[2][2]["message"],"clear_notification")
        self.assertEqual(s.calls[2][2]["data"]["tag"],s.calls[0][2]["data"]["tag"])
        self.assertNotIn(event.key,p.records)
    async def test_separate_windows_and_persons(self):
        p,s=self.profile()
        q,t=self.profile("anna")
        a=rules.Event("windows:binary_sensor.a","windows","Fenster","A")
        b=rules.Event("windows:binary_sensor.b","windows","Fenster","B")
        await p.reconcile(a.key,a)
        await p.reconcile(b.key,b)
        await q.reconcile(a.key,a)
        await p.reconcile(a.key,None)
        self.assertEqual(len(p.records),1)
        self.assertIn(b.key,p.records)
        self.assertNotEqual(s.calls[0][2]["data"]["tag"],s.calls[1][2]["data"]["tag"])
        self.assertNotEqual(s.calls[0][2]["data"]["tag"],t.calls[0][2]["data"]["tag"])
        self.assertEqual(s.calls[0][1],"mobile_app_iphone_max")
        self.assertEqual(t.calls[0][1],"mobile_app_iphone_anna")
    async def test_live_and_push_both_clear(self):
        p,s=self.profile()
        e=rules.Event("processes:timer.a","processes","Timer","A",{"chronometer":True,"when":12345})
        await p.reconcile(e.key,e)
        self.assertEqual(len(s.calls),2)
        self.assertTrue(s.calls[1][2]["data"]["live_update"])
        self.assertNotEqual(s.calls[0][2]["data"]["tag"],s.calls[1][2]["data"]["tag"])
        await p.reconcile(e.key,None)
        self.assertEqual([x[2]["message"] for x in s.calls[2:]],["clear_notification"]*2)
    async def test_unknown_preserves(self):
        p,s=self.profile()
        e=rules.Event("updates:update.a","updates","Update","A")
        await p.reconcile(e.key,e)
        await p.reconcile(e.key,None,preserve=True)
        self.assertEqual(len(s.calls),1)
        self.assertIn(e.key,p.records)
    async def test_saved_records_prevent_resend(self):
        p,s=self.profile()
        e=rules.Event("updates:update.a","updates","Update","A")
        await p.reconcile(e.key,e)
        await p.save()
        q,t=self.profile()
        q.records=p.store.data["records"]
        await q.reconcile(e.key,e)
        self.assertEqual(t.calls,[])
    async def test_retry_clear_and_device_change(self):
        p,s=self.profile()
        e=rules.Event("updates:update.a","updates","Update","A")
        await p.reconcile(e.key,e)
        s.unavailable.add("mobile_app_iphone_max")
        await p.reconcile(e.key,None)
        self.assertIn(e.key,p.records)
        s.unavailable.clear()
        p.retry_after.clear()
        await p.reconcile(e.key,None)
        self.assertNotIn(e.key,p.records)
        await p.reconcile(e.key,e)
        p.settings["actions"]=["notify.mobile_app_new"]
        await p.reconcile(e.key,e)
        self.assertEqual(s.calls[-2][2]["message"],"clear_notification")
        self.assertEqual(s.calls[-1][1],"mobile_app_new")
    async def test_manual_send_and_clear(self):
        p,s=self.profile()
        e=rules.Event("manual:test","manual","Home Notify","Test")
        await p.manual_send(e)
        self.assertIn(e.key,p.manual)
        await p.manual_clear("test")
        self.assertNotIn(e.key,p.manual)
        self.assertEqual(s.calls[-1][2]["message"],"clear_notification")
    async def test_quiet_and_critical(self):
        p,s=self.profile()
        p.quiet=lambda category: category != "water"
        e=rules.Event("windows:binary_sensor.a","windows","Fenster","A")
        await p.reconcile(e.key,e)
        self.assertEqual(s.calls,[])
        c=rules.Event("water:binary_sensor.leak","water","Wasser","A")
        await p.reconcile(c.key,c)
        self.assertEqual(len(s.calls),1)
        await p.reconcile(c.key,None)
        self.assertEqual(s.calls[-1][2]["message"],"clear_notification")
    async def test_live_update_throttle(self):
        p,s=self.profile()
        e=rules.Event("processes:timer.a","processes","Timer","A",{"progress":1,"progress_max":100})
        await p.reconcile(e.key,e)
        next_e=rules.Event(e.key,e.category,e.title,e.message,{"progress":2,"progress_max":100})
        await p.reconcile(e.key,next_e)
        self.assertEqual(len(s.calls),2)
        p.records[e.key]["channels"]["notify.mobile_app_iphone_max|live"]["at"]-=61
        await p.reconcile(e.key,next_e)
        self.assertEqual(len(s.calls),3)
        self.assertTrue(s.calls[-1][2]["data"]["silent"])

if __name__=="__main__":
    unittest.main()
