"""Isolated rules and lifecycle tests; no Home Assistant installation needed."""
import asyncio
from datetime import datetime, timedelta, timezone
import importlib
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "home_notify"
package = types.ModuleType("home_notify_test")
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
relevance = importlib.import_module("home_notify_test.relevance")
rules = importlib.import_module("home_notify_test.rules")
ventilation = importlib.import_module("home_notify_test.ventilation")
extras = importlib.import_module("home_notify_test.extras")
const = importlib.import_module("home_notify_test.const")
speech = importlib.import_module("home_notify_test.speech")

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
for registry in ("area_registry", "device_registry", "entity_registry"):
    setattr(sys.modules["homeassistant.helpers"], registry, fake("homeassistant.helpers." + registry))
fake("homeassistant.helpers.event", async_track_time_interval=lambda *args: lambda: None,
     async_call_later=lambda *args: lambda: None)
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
            self.assertIn("Version 2 verfügbar", e["updates:"+eid].message)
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
        self.assertIn("Nur noch 12 %", rules.classify(s,defaults(),NOW)["battery:sensor.battery"].message)
        s = state("binary_sensor.leak","on",age=40,device_class="moisture")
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

    def test_titles_and_messages(self):
        s=state("binary_sensor.x","on",age=650,device_class="window",friendly_name="Dachfenster Badezimmer")
        e=rules.classify(s,defaults(),NOW,"Badezimmer")["windows:binary_sensor.x"]
        self.assertEqual(e.title,"Badezimmer → Dachfenster")
        self.assertEqual(e.message,"Länger als 10 Min. geöffnet • Fenster schließen empfohlen!")
        self.assertEqual(rules.headline("windows","Badezimmer","Badezimmer"),"Badezimmer → Fenster")
        self.assertEqual(rules.headline("windows","Dachfenster"),"Dachfenster → Fenster")
        self.assertEqual(rules.headline("battery","Thermostat Bad Batterie","Bad"),"Bad → Thermostat")
        self.assertEqual(rules.headline("updates","Router Update","Flur"),"Router → Update")

class RelevanceTests(unittest.TestCase):
    def check(self, category, eid, cls=None, names=(), siblings=(), platform="", covered=False, **settings):
        info=relevance.Info(platform,(eid,*names),frozenset(siblings),covered_group=covered)
        return relevance.is_relevant(category,eid,cls,info,defaults(**settings))
    def test_vehicles(self):
        w="binary_sensor.vorne_links"
        self.assertTrue(self.check("windows",w,"window"))
        self.assertFalse(self.check("windows",w,"window",["Volkswagen"]))
        self.assertFalse(self.check("windows",w,"window",platform="volkswagencarnet"))
        self.assertFalse(self.check("windows",w,"window",siblings=["sensor.x_odometer"]))
        self.assertFalse(self.check("windows",w,"window",["Fahrzeugfenster"]))
        self.assertFalse(self.check("doors","binary_sensor.auto_tuer","door"))
        self.assertTrue(self.check("windows",w,"window",["Volkswagen"],include_entities=[w]))
        self.assertTrue(self.check("windows",w,"window",["Volkswagen"],relevant_only=False))
    def test_house_stays_relevant(self):
        for name in ("Dachfenster Badezimmer","Fenster Carport","Fenster Automatik","Fenster Küche"):
            self.assertTrue(self.check("windows","binary_sensor.a","window",[name]),name)
        self.assertTrue(self.check("doors","binary_sensor.auto_garage","garage_door"))
        self.assertTrue(self.check("doors","binary_sensor.kuehlschrank","door",["Kühlschrank Tür"]))
    def test_noise(self):
        self.assertFalse(self.check("windows","binary_sensor.a","window",siblings=["climate.bad"]))
        self.assertFalse(self.check("windows","binary_sensor.alle","window",covered=True))
        self.assertFalse(self.check("doors","binary_sensor.a","door",["Geschirrspüler Tür"]))
        self.assertFalse(self.check("battery","sensor.a","battery",platform="mobile_app"))
        self.assertFalse(self.check("battery","sensor.a","battery",siblings=["vacuum.robi"]))
        self.assertTrue(self.check("battery","sensor.a","battery",["Thermostat Bad"]))
        self.assertFalse(self.check("processes","timer.a"))
        self.assertTrue(self.check("processes","timer.a",process_entities=["timer.a"]))
    def test_safety_is_never_filtered(self):
        self.assertTrue(self.check("water","binary_sensor.auto","moisture",["Tesla"],covered=True))
        self.assertTrue(self.check("alarm","alarm_control_panel.car",None,["Tesla"]))

class VentilationTests(unittest.TestCase):
    C=ventilation.Climate
    def tip(self,minutes,condition="cloudy",out=(5,80),room=(21,65),rain=False):
        a=ventilation.advise(minutes,condition,self.C(*out),self.C(*room),rain)
        return a and a.image
    def test_weather_first(self):
        self.assertEqual(self.tip(0,"pouring"),"window_rain")
        self.assertEqual(self.tip(0,"lightning"),"window_storm")
        self.assertIsNone(self.tip(0,rain=True))
        self.assertIsNone(self.tip(4.99,rain=True))
        self.assertEqual(self.tip(5,rain=True),"window_rain")
        self.assertEqual(self.tip(0,"pouring",(None,None),(None,None)),"window_rain")
    def test_forecast_delay_configurable_and_without_temperature(self):
        for delay in (0, 3, 10):
            if delay:
                self.assertIsNone(ventilation.advise(delay - 0.01, "cloudy", self.C(), self.C(),
                                                     True, rain_delay_minutes=delay))
            self.assertEqual(ventilation.advise(delay, "cloudy", self.C(), self.C(),
                                                True, rain_delay_minutes=delay).image, "window_rain")
        self.assertIsNone(ventilation.advise(5, "cloudy", self.C(), self.C(), False))
    def test_time_depends_on_outdoor_temperature(self):
        none=(None,None)
        for t,(low,high) in {-5:(5,10),5:(7,15),12:(10,20),20:(12,25),26:(15,30)}.items():
            self.assertEqual(ventilation.limits(t),(low,high))
            self.assertIsNone(self.tip(high-1,out=(t,50),room=none))
            self.assertIsNotNone(self.tip(high,out=(t,50),room=none))
    def test_room(self):
        self.assertIsNone(self.tip(8))                              # still damp, keep airing
        self.assertEqual(self.tip(8,room=(21,50)),"window_good")
        self.assertIsNone(self.tip(3,room=(21,50)))                 # shorter than the minimum
        self.assertEqual(self.tip(8,room=(16,65)),"window_cold")
        self.assertEqual(self.tip(16,out=(30,40),room=(25,50)),"window_heat")
        self.assertEqual(self.tip(16,out=(20,95),room=(21,50)),"window_humid")
        self.assertIsNone(self.tip(300,out=(18,50),room=(26,50)))   # cooling has no time limit
    def test_opening_helps(self):
        self.assertTrue(ventilation.opening_helps(self.C(26,50),self.C(20,50)))
        self.assertFalse(ventilation.opening_helps(self.C(26,50),self.C(25,50)))
        self.assertFalse(ventilation.opening_helps(self.C(23,50),self.C(15,50)))
        self.assertTrue(ventilation.opening_helps(self.C(24,50),self.C(20,50),True))
    def test_open_time_and_doors(self):
        now=NOW
        s=state("binary_sensor.a","on",device_class="door",friendly_name="Schiebetür Wohnzimmer")
        self.assertTrue(rules.ventilates(s))
        e=rules.classify(s,defaults(),now,"Wohnzimmer",60,lambda m: ventilation.advise(m,"rainy",self.C(5),self.C()))
        self.assertEqual(e["doors:binary_sensor.a"].message,"Wetter ungünstig • Tür schließen empfohlen!")
        self.assertTrue(e["doors:binary_sensor.a"].urgent)
        self.assertFalse(rules.ventilates(state("binary_sensor.b","on",device_class="door",friendly_name="Haustür")))
    def test_smoke(self):
        e=rules.classify(state("binary_sensor.r","on",age=20,device_class="smoke",friendly_name="Rauchmelder Flur"),defaults(),NOW,"Flur")
        self.assertEqual(e["alarm:binary_sensor.r"].message,"Rauch erkannt • Sofort prüfen!")
    def test_away(self):
        self.assertEqual(rules.away_event(list("ABCDEF")).message,"Noch offen: A, B, C, D und 2 weitere • Bitte prüfen!")

class GreetingTests(unittest.TestCase):
    def test_morning_sentence(self):
        day = datetime(2028, 9, 15, 7, tzinfo=timezone.utc)
        self.assertEqual(speech.morning_announcement(day, 15, 20, "sunny", ["Biotonne"]),
                         "Guten Morgen! Es ist Freitag, der 15. September. Draußen haben wir angenehme 15 Grad. "
                         "Im Laufe des Tages erwarten wir bis zu 20 Grad bei sonnigem Himmel. "
                         "Und heute nicht vergessen: die Biotonne wird geleert. Ich wünsche dir einen schönen Tag!")
        cold = speech.morning_announcement(day, -5, 0, "cloudy", [])
        self.assertIn("frostige minus 5 Grad", cold)
        self.assertIn("bis zu 0 Grad bei bewölktem Himmel", cold)
        self.assertNotIn("angenehme", cold)
        self.assertNotIn("Müll", cold)
        self.assertIn("heiße 32 Grad", speech.morning_announcement(day, 32, 35, "rainy", []))
        self.assertEqual(speech.morning_announcement(day, None, None, "", []),
                         "Guten Morgen! Es ist Freitag, der 15. September. Ich wünsche dir einen schönen Tag!")

    def test_alarm_and_window_words(self):
        today = datetime(2028, 9, 15, 22, tzinfo=timezone.utc)
        disabled = "2000-01-01 00:00:00"
        self.assertEqual(speech.alarm_time("2028-09-16 06:15:00", disabled, today), "6:15")
        for value in (disabled, "2028-09-15 21:00:00", "06:15:00", "unknown", "unavailable", ""):
            self.assertIsNone(speech.alarm_time(value, disabled, today))
        self.assertIsNone(speech.alarm_time("2099-01-01 00:00:00", "2099-01-01 00:00:00", today))
        self.assertEqual(speech.goodnight_announcement(None), "Gute Nacht!")
        self.assertEqual(speech.goodnight_announcement("6:15", windows=[speech.window_description("Fenster Bad", "Bad")]),
                         "Gute Nacht! Dein Wecker ist auf 6:15 Uhr gestellt. "
                         "Bitte schließe noch das Fenster im Bad vor dem Schlafengehen.")
        self.assertIn("das Dachfenster im Büro und das Fenster im Bad",
                      speech.goodnight_announcement(None, windows=[
                          speech.window_description("Büro Dachfenster", "Büro"), speech.window_description("Fenster", "Bad")]))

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
        h=types.SimpleNamespace(data={}, services=services, states=types.SimpleNamespace(get=lambda _eid: None))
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
        e=rules.Event("manual:test","manual","Adaptive Notification","Test")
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
    async def test_every_push_has_image_and_sound(self):
        p,s=self.profile()
        for c in list(const.CATEGORIES)+["manual"]:
            await p.reconcile(c+":x",rules.Event(c+":x",c,"T","M"))
        self.assertEqual(len(s.calls),len(const.CATEGORIES)+1)
        for call in s.calls:
            d=call[2]["data"]
            self.assertTrue((ROOT/"images"/d["image"].rsplit("/",1)[1]).is_file(),d["image"])
            self.assertIn("sound",d["push"])
        names={"garage","smoke","finished","trash","wind","pollen","winter","vehicle","window_open","windows"}
        names|=set(const.IMAGE_CATEGORIES)|set(ventilation.BAD_WEATHER.values())
        names|={"window_"+x for x in ("cold","heat","humid","good")}
        names|=set(relevance.FINISHED)|{i for _,i in relevance.FINISHED.values()}|{m[2] for m in extras.MODES.values()}
        for name in names:
            self.assertTrue((ROOT/"images"/(name+".jpg")).is_file(),name)
        own=rules.Event("manual:a","manual","T","M",{},"/local/a.jpg")
        self.assertEqual(manager.image_url(own,{"custom_image":"https://x/y.jpg"}),"/local/a.jpg")
        self.assertEqual(manager.image_url(rules.Event("a","water","T","M"),{"custom_image":"https://x/y.jpg"}),"https://x/y.jpg")
        self.assertEqual(manager.image_url(rules.Event("a","water","T","M"),{"custom_image":"/a","image_water":"/b"}),"/b")
        self.assertEqual(manager.image_url(rules.Event("a","water","T","M",picture="/c"),{"image_water":"/b"}),"/c")
    async def test_battery_refresh_is_silent(self):
        p,s=self.profile()
        for level in ("12","11"):
            await p.reconcile("battery:a",rules.Event("battery:a","battery","T",level))
        self.assertNotEqual(s.calls[0][2]["data"]["push"]["sound"],"none")
        self.assertEqual(s.calls[1][2]["data"]["push"]["sound"],"none")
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

class FeatureTests(unittest.IsolatedAsyncioTestCase):
    profile = None

    def make(self, **options):
        calls = []
        class S:
            def has_service(self, *_): return True
            async def async_call(self, domain, service, data, **_): calls.append((domain, service, data))
        states = {}
        h = types.SimpleNamespace(data={}, services=S(), states=types.SimpleNamespace(get=states.get))
        e = types.SimpleNamespace(entry_id="e", title="x", options=options,
                                  data={"person": "person.a", "actions": ["notify.mobile_app_x"]})
        return manager.Profile(h, e), calls, states

    def action(self, verb, profile, key):
        return "HN_" + verb + "_" + rules.tag(profile.entry.entry_id, key)

    async def test_later_and_mute(self):
        p, calls, _ = self.make()
        e = rules.Event("updates:update.a", "updates", "A", "B")
        await p.reconcile(e.key, e)
        self.assertEqual([a["title"] for a in calls[0][2]["data"]["actions"]], ["Später erinnern", "Heute stumm"])
        await p.handle_action(self.action("LATER", p, e.key))
        self.assertEqual(calls[-1][2]["message"], "clear_notification")
        count = len(calls)
        await p.reconcile(e.key, e)
        self.assertEqual(len(calls), count)
        p.muted[e.key]["until"] = 0
        await p.reconcile(e.key, e)
        self.assertEqual(calls[-1][2]["message"], "B")

    async def test_lock_only_selected_and_delivered(self):
        p, calls, _ = self.make(vehicle_entities=["lock.car"])
        e = rules.Event("vehicles:lock.car", "vehicles", "Auto", "offen")
        await p.handle_action(self.action("LOCK", p, e.key))
        self.assertEqual(calls, [])
        await p.reconcile(e.key, e)
        self.assertEqual(calls[0][2]["data"]["actions"][0]["action"], self.action("LOCK", p, e.key))
        await p.handle_action("HN_LOCK_hn_wrong")
        self.assertEqual(len(calls), 1)
        await p.handle_action(self.action("LOCK", p, e.key))
        self.assertEqual(calls[-1], ("lock", "lock", {"entity_id": "lock.car"}))

    async def test_repeat_until_acknowledged(self):
        p, calls, _ = self.make()
        e = rules.Event("water:binary_sensor.w", "water", "Keller", "Wasser")
        await p.reconcile(e.key, e)
        await p.reconcile(e.key, e)
        self.assertEqual(len(calls), 1)
        p.records[e.key]["channels"]["notify.mobile_app_x|push"]["at"] -= 301
        await p.reconcile(e.key, e)
        self.assertEqual(len(calls), 2)
        await p.handle_action(self.action("ACK", p, e.key))
        p.records[e.key]["channels"]["notify.mobile_app_x|push"]["at"] -= 301
        await p.reconcile(e.key, e)
        self.assertEqual(len(calls), 2)

    async def test_recipients(self):
        p, calls, states = self.make(exclude_areas=["gast"])
        states["person.a"] = state("person.a", "not_home")
        window = rules.Event("windows:binary_sensor.a", "windows", "F", "M", area="flur")
        await p.reconcile(window.key, window)
        other = rules.Event("battery:sensor.b", "battery", "B", "M", area="gast")
        await p.reconcile(other.key, other)
        self.assertEqual(calls, [])
        water = rules.Event("water:binary_sensor.w", "water", "W", "M", area="gast")
        await p.reconcile(water.key, water)
        states["person.a"] = state("person.a", "home")
        await p.reconcile(window.key, window)
        self.assertEqual([c[2]["title"] for c in calls], ["W", "F"])

    async def test_greetings_specific_speakers_and_tones(self):
        from urllib.parse import parse_qs, urlparse
        p, calls, states = self.make(speakers=["media_player.normal"], morning_speakers=["media_player.kueche"],
                                     goodnight_speakers=["media_player.schlafzimmer"], tts_entity="tts.stimme",
                                     morning_gong=False, goodnight_gong=True, guest_mode_entity="input_boolean.gastmodus",
                                     guest_areas=["schlafzimmer"])
        for eid in ["media_player.normal", "media_player.kueche", "media_player.schlafzimmer", "input_boolean.gastmodus"]:
            states[eid] = state(eid, "off" if eid.startswith("input_boolean.") else "idle")
        p.info = lambda s: types.SimpleNamespace(area_id=s.entity_id.split(".")[1])
        p.empty_minutes = lambda room, now: 0 if room == "normal" else 60
        p.tts_engine = lambda: None
        morning = rules.Event("morning:home", "morning", "Morgen", "Fallback", speech="Guten Morgen!")
        night = rules.Event("goodnight:home", "goodnight", "Nacht", "Fallback", speech="Gute Nacht!")
        with patch("home_notify_test.signals.pause", AsyncMock()):
            await p.announce(morning)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][2]["entity_id"], "media_player.kueche")
            self.assertEqual(parse_qs(urlparse(calls[0][2]["media_content_id"]).query)["message"], ["Guten Morgen!"])
            calls.clear()
            await p.announce(night)
            self.assertEqual(len(calls), 2)
            self.assertTrue(all(c[2]["entity_id"] == "media_player.schlafzimmer" for c in calls))
            self.assertIn("hinweis.wav", calls[0][2]["media_content_id"])
            calls.clear()
            states["input_boolean.gastmodus"].state = "on"
            await p.announce(night)
            self.assertEqual(calls, [])  # never fall back to another room in guest mode

    async def test_night_toggle_selected_window_alarm_and_clean_check(self):
        p, calls, states = self.make(goodnight_trigger_entity="input_boolean.nachtmodus",
                                     goodnight_alarm_entity="input_datetime.wecker_pascal",
                                     goodnight_windows=["binary_sensor.bad"])
        local = datetime(2028, 9, 15, 22, 30, tzinfo=timezone.utc)
        states["input_boolean.nachtmodus"] = state("input_boolean.nachtmodus", "off")
        states["input_datetime.wecker_pascal"] = state("input_datetime.wecker_pascal", "2028-09-16 06:15:00")
        states["binary_sensor.bad"] = state("binary_sensor.bad", "on", device_class="window", friendly_name="Fenster Bad")
        p.info = lambda s: types.SimpleNamespace(area="Bad")
        p.nobody_home = lambda: False
        p.settling = lambda _: False
        current = {}
        with patch.object(manager.dt_util, "now", lambda: local):
            p.goodnight_event(current, local.timestamp(), ["Fenster Küche"], set())
            self.assertEqual(current, {})  # clock is ignored when the toggle is configured
            states["input_boolean.nachtmodus"].state = "on"
            p.goodnight_event(current, local.timestamp() + 1, ["Fenster Küche"], set())
            event = next(iter(current.values()))
            self.assertIn("6:15 Uhr", event.speech)
            self.assertIn("das Fenster im Bad vor dem Schlafengehen", event.speech)
            self.assertNotIn("Küche", event.speech)
            self.assertIn("Fenster Küche", event.message)
            first_key = event.key
            current.clear()
            p.goodnight_event(current, local.timestamp() + 30, [], set())
            self.assertEqual(next(iter(current)), first_key)
            current.clear()
            states["input_boolean.nachtmodus"].state = "off"
            p.goodnight_event(current, local.timestamp() + 60, [], set())
            self.assertEqual(current, {})
            states["binary_sensor.bad"].state = "off"
            states["input_datetime.wecker_pascal"].state = "2000-01-01 00:00:00"
            states["input_boolean.nachtmodus"].state = "on"
            p.goodnight_event(current, local.timestamp() + 61, [], set())
            event = next(iter(current.values()))
            self.assertNotEqual(first_key, event.key)
            self.assertEqual(event.speech, "Gute Nacht!")
            self.assertTrue(event.speech_only)
            await p.reconcile(event.key, event)
            self.assertEqual(calls, [])  # clean goodnight is speech only

    def test_quick_reopen_restarts_ventilation_time(self):
        p, _, _ = self.make()
        eid = "binary_sensor.window"
        p.opened[eid] = (NOW - timedelta(minutes=20)).timestamp()
        new = state(eid, "on", device_class="window")
        old = state(eid, "off", device_class="window")
        p.urgent_event(types.SimpleNamespace(data={"old_state": old, "new_state": new}))
        self.assertEqual(p.open_age(new, NOW), 0)

    async def test_forecast_refresh_after_grace_period(self):
        p, calls, states = self.make(weather_entity="weather.outside", rain_delay_minutes=5)
        window = state("binary_sensor.window", "on", device_class="window")
        states[window.entity_id] = window
        p.hass.states.async_all = lambda *_: list(states.values())
        p.ask = AsyncMock(return_value={"forecast": [
            {"datetime": (NOW + timedelta(hours=1)).isoformat(), "condition": "rainy"}]})
        with patch.object(manager.dt_util, "parse_datetime", datetime.fromisoformat, create=True):
            await p.update_forecast(NOW)
            self.assertTrue(p.rain_soon)
            p.ask.return_value = {"forecast": []}
            await p.update_forecast(NOW + timedelta(minutes=4))
            self.assertEqual(p.ask.await_count, 1)
            await p.update_forecast(NOW + timedelta(minutes=5))
            self.assertEqual(p.ask.await_count, 2)
            self.assertFalse(p.rain_soon)
            await p.update_forecast(NOW + timedelta(minutes=6))
            self.assertEqual(p.ask.await_count, 2)

    async def test_guest_mode_local_outputs_not_phone(self):
        lamps = ["light.gast", "light.flur"]
        speakers = ["media_player.gast", "media_player.flur"]
        p, calls, states = self.make(guest_mode_entity="input_boolean.gastmodus",
                                     guest_areas=["gast"], signal_lights=lamps,
                                     speakers=speakers, tts_entity="tts.stimme")
        for eid in [*lamps, *speakers, "input_boolean.gastmodus"]:
            states[eid] = state(eid, "on")
        states["person.a"] = state("person.a", "home")
        p.info = lambda s: types.SimpleNamespace(area_id=s.entity_id.split(".")[1])
        p.empty_minutes = lambda area, now: 0 if area == "gast" else None
        p.tts_engine = lambda: None
        p.nobody_home = lambda: False
        tasks = []
        p.hass.async_create_task = lambda coro: tasks.append(asyncio.create_task(coro))

        async def drain():
            while tasks:
                batch = tasks[:]
                tasks.clear()
                await asyncio.gather(*batch)

        def targets(domain):
            selected = set()
            for d, _, data in calls:
                if d == domain:
                    values = data["entity_id"]
                    selected.update([values] if isinstance(values, str) else values)
            return selected

        # The presence fallback cannot select a guest room; danger alerts are heard there, lamps stay off.
        self.assertEqual(p.speakers_for("finished"), ["media_player.flur"])
        with patch("home_notify_test.signals.pause", AsyncMock()):
            for idx, enabled in enumerate((True, False)):
                calls.clear()
                states["input_boolean.gastmodus"].state = "on" if enabled else "off"
                event = rules.Event(f"water:binary_sensor.leak{idx}", "water", "Keller", "Wasser erkannt")
                await p.reconcile(event.key, event)
                await drain()
                self.assertEqual([x[2]["message"] for x in calls if x[0] == "notify"], ["Wasser erkannt"])
                self.assertEqual(targets("media_player"), set(speakers))
                self.assertEqual(targets("light"), set(lamps[1:] if enabled else lamps))

        # Queued speech also rechecks the switch before playing the gong or text.
        calls.clear()
        states["input_boolean.gastmodus"].state = "on"
        p.settings["guest_areas"] = ["gast", "flur"]
        with patch("home_notify_test.signals.pause", AsyncMock()):
            await p.announce(rules.Event("finished:a", "finished", "Bad", "Fertig"))
        self.assertEqual(calls, [])
        self.assertEqual(p.guest_targets(lamps), [])

    async def test_guest_mode_restores_window_light(self):
        p, calls, states = self.make(guest_mode_entity="input_boolean.gastmodus", guest_areas=["gast"],
                                     window_lights=["light.gast", "light.flur"])
        states["input_boolean.gastmodus"] = state("input_boolean.gastmodus", "off")
        p.info = lambda s: types.SimpleNamespace(area_id=s.entity_id.split(".")[1])
        p.night = lambda: False
        p.empty_minutes = lambda area, now: 0
        current = {}
        for area in ("gast", "flur"):
            eid = "binary_sensor." + area
            states[eid] = state(eid, "on", device_class="window")
            states["light." + area] = state("light." + area, "off")
            key = "windows:" + eid
            current[key] = rules.Event(key, "windows", "Fenster", "Fenster schließen empfohlen!")
        await p.update_window_lights(current, 100)
        self.assertEqual(set(p.window_red), {"light.gast", "light.flur"})
        for lamp in ("light.gast", "light.flur"):
            states[lamp].state = "on"
            states[lamp].attributes["rgb_color"] = (255, 0, 0)
        calls.clear()
        states["input_boolean.gastmodus"].state = "on"
        await p.update_window_lights(current, 120)
        self.assertEqual(calls, [("light", "turn_off", {"entity_id": "light.gast"})])
        self.assertEqual(set(p.window_red), {"light.flur"})
        calls.clear()
        states["light.gast"].state = "off"
        states["input_boolean.gastmodus"].state = "off"
        await p.update_window_lights(current, 140)
        self.assertEqual(calls[0][2]["entity_id"], "light.gast")
        self.assertEqual(set(p.window_red), {"light.gast", "light.flur"})

    async def test_doorbell_and_power(self):
        p, calls, states = self.make(doorbell_entity="binary_sensor.bell", doorbell_camera="camera.door",
                                     power_entities=["sensor.washer"], area_pictures=False)
        off, on = state("binary_sensor.bell", "off"), state("binary_sensor.bell", "on")
        self.assertTrue(p.doorbell_pressed(off, on))
        self.assertFalse(p.doorbell_pressed(on, off))
        self.assertFalse(p.doorbell_pressed(None, on))
        await p.ring()
        await p.ring()
        self.assertEqual(len(calls), 1)
        data = calls[0][2]["data"]
        self.assertEqual((data["image"], data["entity_id"]), ("/api/camera_proxy/camera.door", "camera.door"))
        p.info = lambda s: relevance.Info("", (), frozenset(), "Waschküche", "wk", "", False)
        washer = state("sensor.washer", "400", friendly_name="Waschmaschine Leistung", unit_of_measurement="W")
        states["sensor.washer"] = washer
        p.track_power(1000)
        p.track_power(2000)
        washer.state = "1"
        p.track_power(2100)
        self.assertNotIn("sensor.washer", p.finished)
        p.track_power(2400)
        current = {}
        p.track_processes(current, 2400)
        event = current["finished:sensor.washer"]
        self.assertEqual((event.title, event.image), ("Waschküche → Waschmaschine", "laundry_done"))

    def test_frost(self):
        room, out = ventilation.Climate(20, 50), ventilation.Climate(-2, 80)
        tip = ventilation.advise(6, "cloudy", out, room, False, 2)
        self.assertTrue(tip.urgent and tip.message.startswith("Frost"))
        self.assertIsNone(ventilation.advise(3, "cloudy", out, room, False, 2))


class DetailedSettingsTests(unittest.IsolatedAsyncioTestCase):
    def test_topics_are_independent_and_legacy_mutes_keep_working(self):
        topics = importlib.import_module("home_notify_test.topics")
        settings = defaults(phone_off=["reminder", "danger"], speak_categories=["morning"], light_categories=["goodnight"])
        self.assertTrue(topics.phone_disabled("morning", settings))
        self.assertTrue(topics.phone_disabled("goodnight", settings))
        self.assertTrue(topics.phone_disabled("water", settings))
        self.assertTrue(topics.phone_disabled("alarm", settings))
        self.assertEqual(topics.shown("morning", settings, const.CATEGORIES),
                         {"topic_phone": False, "topic_speak": True, "topic_light": False})
        self.assertEqual(topics.shown("goodnight", settings, const.CATEGORIES),
                         {"topic_phone": False, "topic_speak": False, "topic_light": True})
        change = topics.changes("morning", settings,
                               {"topic_phone": True, "topic_speak": False, "topic_light": True}, const.CATEGORIES)
        merged = {**settings, **change}
        self.assertFalse(topics.phone_disabled("morning", merged))
        self.assertTrue(topics.phone_disabled("goodnight", merged))
        self.assertTrue(topics.phone_disabled("water", merged))
        self.assertIn("goodnight", merged["light_categories"])
        self.assertIn("morning", merged["light_categories"])
        self.assertNotIn("morning", merged["speak_categories"])

    def test_every_editor_has_a_default_example(self):
        templates = importlib.import_module("home_notify_test.speech_templates")
        examples = importlib.import_module("home_notify_test.speech_examples").speech_examples()
        self.assertEqual(set(examples), set(templates.TEMPLATE_DEFAULTS))
        self.assertEqual(examples["voice_variant_doorbell"], "Es klingelt.")
        self.assertEqual(examples["voice_morning_date"], templates.GREETING_DEFAULTS["voice_morning_date"])

    async def test_sonos_announce_same_volume_is_batched(self):
        p, calls, states = FeatureTests().make(speakers=["media_player.kueche", "media_player.essen"])
        for eid in p.settings["speakers"]:
            states[eid] = state(eid, "playing", volume_level=0.1)
        await p.play(p.settings["speakers"], "/home_notify/sounds/gong.wav")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2]["entity_id"], ["media_player.kueche", "media_player.essen"])
        self.assertTrue(calls[0][2]["announce"])
        states["media_player.essen"].attributes["volume_level"] = .7
        calls.clear()
        await p.play(p.settings["speakers"], "/home_notify/sounds/gong.wav")
        self.assertEqual({c[2]["extra"]["volume"] for c in calls}, {35, 70})
        self.assertTrue(all(c[2]["announce"] for c in calls))

    async def test_light_waits_for_audio_and_restores_native_color(self):
        p, calls, states = FeatureTests().make(signal_lights=["light.bad"], light_follow_audio=True)
        lamp = state("light.bad", "on", color_mode="xy", xy_color=(.4, .5), brightness=80)
        states[lamp.entity_id] = lamp
        finish = asyncio.Event()
        async def announce(event, ready, measure):
            self.assertTrue(measure)
            ready.set()
            await finish.wait()
            return True
        p.announce = announce
        event = rules.Event("morning:home", "morning", "Guten Morgen", "Guten Morgen!")
        task = asyncio.create_task(p.send_signal(event, [lamp.entity_id], True))
        for _ in range(10):
            await asyncio.sleep(0)
            if calls:
                break
        self.assertEqual(calls[0][2]["brightness_pct"], 100)
        self.assertFalse(task.done())
        self.assertEqual(len(calls), 1)  # stays on while audio is playing
        finish.set()
        await task
        self.assertEqual(calls[-1], ("light", "turn_on", {"entity_id": lamp.entity_id, "brightness": 80, "xy_color": [.4, .5]}))

    async def test_hue_scene_and_adaptive_auto_restore(self):
        lighting = importlib.import_module("home_notify_test.light_restore")
        p, calls, states = FeatureTests().make(light_restore_mode="auto",
            restore_hue_selects=["select.kueche_scene", "select.bad_scene"],
            restore_adaptive_switches=["switch.adaptive_lighting_bad"])
        kitchen = state("light.kueche", "on", brightness=60)
        bath = state("light.bad", "on", brightness=100)
        states.update({kitchen.entity_id: kitchen, bath.entity_id: bath})
        states["select.kueche_scene"] = state("select.kueche_scene", "Entspannen", options=["Entspannen", "Hell"])
        states["select.bad_scene"] = state("select.bad_scene", "Hell", options=["Hell"])
        states["switch.adaptive_lighting_bad"] = state("switch.adaptive_lighting_bad", "on",
            configuration={"lights": ["light.bad"]}, manual_control=[])
        p.info = lambda s: types.SimpleNamespace(area_id=s.entity_id.split(".")[1].removesuffix("_scene"))
        plan = lighting.capture(p, [kitchen, bath])
        self.assertEqual(plan["adaptive"], {"light.bad": "switch.adaptive_lighting_bad"})
        self.assertEqual(len(plan["hue"]), 1)
        await lighting.pause_adaptive(p, plan)
        states["select.kueche_scene"].state = "unknown"  # the temporary color deactivated scene
        await lighting.restore(p, [kitchen, bath], plan)
        self.assertIn(("select", "select_option", {"entity_id": "select.kueche_scene", "option": "Entspannen"}), calls)
        self.assertEqual([x[2]["manual_control"] for x in calls if x[0] == "adaptive_lighting"], [True, False])
        self.assertNotIn("select.bad_scene", [x[2]["entity_id"] for x in calls if x[0] == "select"])
        self.assertFalse(any(x[0] == "switch" for x in calls))
        # Already-manual and originally off lights are never reset by scene restoration.
        states["switch.adaptive_lighting_bad"].attributes["manual_control"] = ["light.bad"]
        kitchen.state = "off"
        plan = lighting.capture(p, [kitchen, bath])
        self.assertEqual(plan["manual"], {"light.bad"})
        self.assertFalse(plan["hue"])
        calls.clear()
        await lighting.pause_adaptive(p, plan)
        await lighting.restore(p, [kitchen, bath], plan)
        self.assertEqual(calls[0], ("light", "turn_off", {"entity_id": "light.kueche"}))
        self.assertFalse(any(x[0] == "adaptive_lighting" for x in calls))

    async def test_window_light_releases_adaptive_after_closing(self):
        p, calls, states = FeatureTests().make(window_lights=["light.bad"], light_restore_mode="adaptive",
                                             restore_adaptive_switches=["switch.adaptive"])
        p.info = lambda s: types.SimpleNamespace(area_id="bad")
        p.night = lambda: False
        p.empty_minutes = lambda *_: 0
        lamp = state("light.bad", "on", brightness=75)
        states[lamp.entity_id] = lamp
        states["binary_sensor.fenster"] = state("binary_sensor.fenster", "on", device_class="window")
        states["switch.adaptive"] = state("switch.adaptive", "on",
                                          configuration={"lights": ["light.bad"]}, manual_control=[])
        key = "windows:binary_sensor.fenster"
        event = rules.Event(key, "windows", "Bad → Fenster", "Fenster schließen empfohlen!")
        await p.update_window_lights({key: event}, 100)
        self.assertEqual(calls[0][2]["manual_control"], True)
        self.assertEqual(calls[1][2]["rgb_color"], [255, 0, 0])
        lamp.attributes["rgb_color"] = (255, 0, 0)
        states["binary_sensor.fenster"].state = "off"
        await p.update_window_lights({}, 130)
        self.assertEqual(calls[-2][2]["brightness"], 75)
        self.assertEqual(calls[-1][2]["manual_control"], False)
        self.assertFalse(p.window_red)


if __name__ == "__main__":
    unittest.main()
