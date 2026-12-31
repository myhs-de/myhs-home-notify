from custom_components.home_notify.config_flow import PAGES, SUBMENUS
from datetime import timedelta, datetime, timezone
import json, pytest
from homeassistant.setup import async_setup_component
from homeassistant.core import SupportsResponse
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service
A="notify.mobile_app_test"
@pytest.fixture(autouse=True)
def _e(enable_custom_integrations): yield

class H:
    def __init__(s,hass,freezer): s.h=hass; s.f=freezer; s.src=MockConfigEntry(domain="demo"); s.src.add_to_hass(hass)
    async def go(s,**kw):
        left=timedelta(**kw)
        while left>timedelta(0):
            st=min(left,timedelta(seconds=31)); left-=st; s.f.tick(st)
            async_fire_time_changed(s.h); await s.h.async_block_till_done(wait_background_tasks=True)
    def ent(s,eid,val,name,cls,area=None,dev=None,plat="zha",man="X",**a):
        dom,obj=eid.split("."); x=dr.async_get(s.h).async_get_or_create(config_entry_id=s.src.entry_id,identifiers={("demo",dev or obj)},name=dev or obj,manufacturer=man)
        if area: dr.async_get(s.h).async_update_device(x.id,area_id=area)
        er.async_get(s.h).async_get_or_create(dom,plat,obj,device_id=x.id,suggested_object_id=obj)
        s.h.states.async_set(eid,val,{"device_class":cls,"friendly_name":name,**a})
    def set(s,eid,val,**a):
        o=s.h.states.get(eid); s.h.states.async_set(eid,val,{**(o.attributes if o else {}),**a})
    def new(s):
        r=[(c.data.get("title"),c.data["message"],c.data.get("data",{})) for c in s.calls]; s.calls.clear(); return r
    def msgs(s): return [(a,b) for a,b,_ in s.new()]
    async def setup(s,**opt):
        s.h.config.components.update({"mobile_app","person"}); assert await async_setup_component(s.h,"http",{})
        s.calls=async_mock_service(s.h,"notify","mobile_app_test")
        s.h.states.async_set("person.max","home",{"device_trackers":["device_tracker.x"]})
        s.e=MockConfigEntry(domain="home_notify",title="Max",data={"person":"person.max","actions":[A],"live_enabled":False,**opt}); s.e.add_to_hass(s.h)
        assert await s.h.config_entries.async_setup(s.e.entry_id); await s.h.async_block_till_done()
        return s

@pytest.fixture
def k(hass,freezer):
    freezer.move_to("2026-12-26 11:00:00+00:00"); return H(hass,freezer)

async def test_window(k,hass):
    area=ar.async_get(hass).async_create("Badezimmer",picture="/api/image/serve/x/512x512").id
    k.ent("sensor.t","21","T","temperature",area,"Klima",unit_of_measurement="°C"); k.ent("sensor.h","65","H","humidity",area,"Klima",unit_of_measurement="%")
    k.ent("binary_sensor.dach","off","Dachfenster Badezimmer","window",area)
    k.ent("binary_sensor.auto","on","Fenster vorne links","window",man="Volkswagen")
    hass.states.async_set("weather.w","cloudy",{"temperature":5,"humidity":80,"temperature_unit":"°C","wind_speed":10,"wind_speed_unit":"km/h"})
    await k.setup(); await k.go(seconds=62); assert k.new()==[]
    k.set("binary_sensor.dach","on"); await k.go(minutes=8); assert k.new()==[]
    k.set("sensor.h","50"); await k.go(seconds=62)
    n=k.new(); assert [x[:2] for x in n]==[("Badezimmer → Dachfenster","Raumluft ausgewogen • Fenster schließen empfohlen!")],n
    assert n[0][2]["image"]=="/api/image/serve/x/512x512" and n[0][2]["push"]["sound"]=="EarInteraction_Complete.caf"
    await k.go(minutes=20); assert k.new()==[]           # no repeats
    k.set("weather.w","pouring"); await k.go(seconds=31)
    n=k.new(); assert len(n)==1 and n[0][1].startswith("Wetter ungünstig") and n[0][2]["push"]["sound"]=="LiveTranslationStart.caf"
    k.set("weather.w","cloudy"); await k.go(minutes=2); assert k.new()==[]
    k.set("person.max","not_home"); await k.go(seconds=31)
    n=k.msgs(); assert n==[("Zuhause → Niemand da","Noch offen: Dachfenster Badezimmer • Bitte prüfen!")],n
    k.set("person.max","home"); await k.go(seconds=31); assert k.msgs()==[(None,"clear_notification")]
    # restart keeps the opening time and does not resend
    assert await hass.config_entries.async_reload(k.e.entry_id); await k.go(minutes=2); assert k.new()==[]
    k.set("binary_sensor.dach","off"); await k.go(seconds=31); assert k.msgs()==[(None,"clear_notification")]
    p=await hass.services.async_call("home_notify","preview",{"person":"person.max"},blocking=True,return_response=True)
    json.dumps(p); assert {i["entity_id"]:i["reason"] for i in p["hidden"]}=={"binary_sensor.auto":"Fahrzeug"} and len(p["monitored"]["windows"])==1

async def test_group_forecast_cooling(k,hass):
    await hass.config.async_set_time_zone("Europe/Berlin"); k.f.move_to("2026-07-10 10:00:00+00:00")
    area=ar.async_get(hass).async_create("Büro").id
    k.ent("sensor.t","26","T","temperature",area,"Klima",unit_of_measurement="°C"); k.ent("sensor.h","50","H","humidity",area,"Klima")
    k.ent("binary_sensor.f","off","Fenster Büro","window",area)
    k.ent("binary_sensor.s","off","Schiebetür Büro","door",area)
    hass.states.async_set("binary_sensor.alle","off",{"device_class":"window","friendly_name":"Alle","entity_id":["binary_sensor.f","binary_sensor.s"]})
    hass.states.async_set("weather.w","sunny",{"temperature":20,"humidity":50,"temperature_unit":"°C"})
    fc={"on":False}
    async def forecast(call):
        return {"weather.w":{"forecast":[{"datetime":(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),"condition":"rainy" if fc["on"] else "sunny"}]}}
    hass.services.async_register("weather","get_forecasts",forecast,supports_response=SupportsResponse.ONLY)
    await k.setup(); await k.go(seconds=62)
    n=k.msgs(); assert n==[("Büro → Fenster","Draußen kühler als drinnen • Fenster öffnen sinnvoll!")],n
    for e in("binary_sensor.f","binary_sensor.alle"): k.set(e,"on")
    await k.go(minutes=50); assert k.msgs()==[(None,"clear_notification")]    # cooling: no time limit, group silent
    fc["on"]=True; await k.go(minutes=16)
    n=k.msgs(); assert n==[("Büro → Fenster","Regen zieht auf • Fenster schließen empfohlen!")],n

async def test_processes(k,hass):
    hass.states.async_set("sensor.wm","off",{"friendly_name":"Waschmaschine"}); hass.states.async_set("timer.t","idle",{"friendly_name":"Eier"})
    await k.setup(process_entities=["sensor.wm","timer.t"]); await k.go(seconds=62)
    k.set("sensor.wm","Läuft"); await k.go(minutes=10)
    n=k.new(); assert len(n)==1 and n[0][2]["push"]["sound"]=="none"
    k.set("sensor.wm","unavailable"); await k.go(minutes=3); assert k.new()==[]
    k.set("sensor.wm","off"); await k.go(minutes=3)
    n=k.msgs(); assert ("Waschmaschine → Vorgang","Fertig • Wäsche ausräumen!") in n and (None,"clear_notification") in n,n
    await k.go(minutes=30); assert k.new()==[]
    k.set("timer.t","active",finishes_at=(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat()); await k.go(minutes=1); k.new()
    k.set("timer.t","idle"); await k.go(minutes=2); assert k.msgs()==[(None,"clear_notification")]       # cancelled
    k.set("timer.t","active",finishes_at=(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat()); await k.go(minutes=2); k.new()
    k.set("timer.t","idle"); await k.go(minutes=1); assert ("Eier → Timer","Zeit abgelaufen • Jetzt nachsehen!") in k.msgs()
    k.set("sensor.wm","Läuft"); await k.go(seconds=62); assert (None,"clear_notification") in k.msgs()
    await k.go(hours=7); k.new()

async def test_house(k,hass):
    await hass.config.async_set_time_zone("Europe/Berlin"); k.f.move_to("2026-12-28 05:50:00+00:00")
    hass.states.async_set("alarm_control_panel.a","armed_home"); hass.states.async_set("calendar.m","on",{"message":"Biotonne"})
    hass.states.async_set("sensor.p","3",{"friendly_name":"Gräserpollen"}); hass.states.async_set("sensor.wind","5",{"unit_of_measurement":"m/s"})
    hass.states.async_set("weather.w","cloudy",{"temperature":10,"wind_speed":10,"wind_speed_unit":"km/h"})
    hass.states.async_set("binary_sensor.car","on",{"friendly_name":"Kombi Türen"}); hass.states.async_set("binary_sensor.w","off",{"device_class":"moisture","friendly_name":"Wasser"})
    await k.setup(morning_summary=False,trash_evening=False,sensor_check=False,mold_warning=False,mode_entity="alarm_control_panel.a",trash_calendars=["calendar.m"],pollen_entities=["sensor.p"],wind_limit=28,wind_entity="sensor.wind",winter_temperature=16,vehicle_entities=["binary_sensor.car"],critical_alerts=True)
    await k.go(seconds=62); assert k.msgs()==[("Außenbereich → Gräserpollen","Pollenbelastung hoch (Stufe 3) • Fenster geschlossen halten!")]
    await k.go(minutes=11); assert k.msgs()==[("Erinnerung → Müllabfuhr","Heute Biotonne • Tonne rausstellen!")]
    k.set("alarm_control_panel.a","arming"); await k.go(seconds=31); k.set("alarm_control_panel.a","armed_away"); await k.go(seconds=31)
    n=k.new(); assert n[0][:2]==("Gebäude → Abwesend","Haus verlassen • Überwachung aktiv") and n[0][2]["push"]["sound"]=="lock.caf"
    await k.go(minutes=6); assert k.msgs()==[(None,"clear_notification")]
    k.set("sensor.wind","9"); await k.go(seconds=31); assert k.msgs()==[("Außenbereich → Wind","Wind zu stark • Markisen und Jalousien prüfen!")]
    k.set("sensor.wind","7"); await k.go(minutes=2); assert k.new()==[]
    k.set("sensor.wind","3"); await k.go(seconds=31); assert k.msgs()==[(None,"clear_notification")]
    k.set("binary_sensor.w","on"); await k.go(seconds=31); n=k.new(); assert n[0][2]["push"]=={"sound":{"name":"default","critical":1,"volume":1.0}}
    await k.go(minutes=30); assert ("Kombi Türen → Fahrzeug","Seit über 30 Min. nicht verriegelt • Fahrzeug prüfen!") in k.msgs()
    await k.go(hours=5); n=k.msgs(); assert ("Zentral → Heizung","Seit 5 Std. unter 16 °C • Winterbetrieb einstellen empfohlen!") in n and (None,"clear_notification") in n,n
    await k.go(hours=26); n=k.msgs(); assert not any(t=="Zentral → Heizung" for t,_ in n),n

async def open_section(k,hass,sec):
    r=await hass.config_entries.options.async_init(k.e.entry_id); assert r["type"]=="menu"
    for step in [m for m,pages in SUBMENUS.items() if sec in pages]+[sec]:
        r=await hass.config_entries.options.async_configure(r["flow_id"],{"next_step_id":step})
    return r

async def test_flow_and_services(k,hass,hass_client_no_auth):
    await k.setup(custom_image="/local/alt.jpg")
    for sec in PAGES:
        r=await open_section(k,hass,sec); assert r["type"]=="form",(sec,r)
        ui=r["data_schema"]({"actions":[A]} if sec=="output" else {})
        r=await hass.config_entries.options.async_configure(r["flow_id"],ui); assert r["type"]=="create_entry",(sec,r)
        await hass.async_block_till_done()
    assert k.e.options["custom_image"]=="" and k.e.options["actions"]==[A] and "person" not in k.e.options
    r=await hass.config_entries.options.async_init(k.e.entry_id)
    r=await hass.config_entries.options.async_configure(r["flow_id"],{"next_step_id":"menu_test"}); r=await hass.config_entries.options.async_configure(r["flow_id"],{"next_step_id":"preview"}); assert r["type"]=="form"
    r=await hass.config_entries.options.async_configure(r["flow_id"],{}); assert r["type"]=="menu"
    r=await open_section(k,hass,"pictures")
    r=await hass.config_entries.options.async_configure(r["flow_id"],r["data_schema"]({"image_water":"falsch"})); assert r["errors"]=={"image_water":"invalid_image"}
    call=lambda s,**d: hass.services.async_call("home_notify",s,{"person":"person.max",**d},blocking=True)
    from custom_components.home_notify.manager import SAMPLES
    await call("test",kind="all"); n=k.new(); assert len(n)==len(SAMPLES)
    c=await hass_client_no_auth()
    for _,_,d in n:
        x=await c.get(d["image"]); assert x.status==200 and x.content_type=="image/jpeg"
    await k.go(minutes=11); n=k.new(); assert sum(x[1]=="clear_notification" for x in n)==len(SAMPLES)
    await call("send",event_id="u",title="Zimmer → Urlaub",message="M",image="mode_vacation",urgent=True,duration=1,url="/lovelace/0")
    n=k.new(); assert n[0][2]["image"].endswith("mode_vacation.jpg") and n[0][2]["url"]=="/lovelace/0" and "push" not in n[0][2]
    await k.go(minutes=2); assert k.msgs()==[(None,"clear_notification")]
    assert await hass.config_entries.async_unload(k.e.entry_id)


async def test_rain_forecast_ventilation_grace(k, hass):
    await hass.config.async_set_time_zone("Europe/Berlin")
    area = ar.async_get(hass).async_create("Büro").id
    k.ent("binary_sensor.f", "off", "Fenster", "window", area)
    k.ent("binary_sensor.g", "off", "Dachfenster", "window", area)
    hass.states.async_set("weather.w", "cloudy", {"temperature": 18, "temperature_unit": "°C"})
    forecast = {"rain": True}

    async def get_forecast(call):
        return {"weather.w": {"forecast": [{
            "datetime": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            "condition": "rainy" if forecast["rain"] else "cloudy"}]}}

    hass.services.async_register("weather", "get_forecasts", get_forecast, supports_response=SupportsResponse.ONLY)
    await k.setup(weather_entity="weather.w", rain_delay_minutes=5)
    await k.go(minutes=2)
    k.new()
    # Closing before the grace period expires does not generate a message.
    k.set("binary_sensor.f", "on")
    await k.go(minutes=3)
    assert k.msgs() == []
    k.set("binary_sensor.f", "off")
    await k.go(minutes=1)
    assert k.msgs() == []
    # Each window has its own ventilation period, starting over after closure.
    k.set("binary_sensor.f", "on")
    await k.go(minutes=3)
    k.set("binary_sensor.g", "on")
    assert k.msgs() == []
    await k.go(minutes=3)
    assert k.msgs() == [("Büro → Fenster", "Regen zieht auf • Fenster schließen empfohlen!")]
    # The forecast no longer calls for rain when the second window is eligible.
    forecast["rain"] = False
    await k.go(minutes=3)
    assert k.msgs() == []
    k.set("binary_sensor.f", "off")
    k.set("binary_sensor.g", "off")
    await k.go(minutes=1)
    k.new()
    # Rain already falling remains an immediate weather warning.
    hass.states.async_set("weather.w", "rainy", {"temperature": 18, "temperature_unit": "°C"})
    k.set("binary_sensor.f", "on")
    await k.go(seconds=62)
    assert k.msgs() == [("Büro → Fenster", "Wetter ungünstig • Fenster schließen empfohlen!")]
