// Personal build: adds the calendars synced to the phone itself (PhoneCalendar.kt) to the agent's calendar, so the
// Agenda widgets also show a calendar that has no ICS address. Asks for Android's calendar permission once.
const ASKED = 'phoneCalendarAsked';

/**
 * The agent's calendar (or null when it could not be read) with the phone's events added. Events that the agent
 * already has (same title and start) are left out, so a calendar in both places shows once.
 */
export function withPhoneEvents(cal, bridge) {
  if (!bridge?.phoneCalendar) return cal;
  let phone;
  try { phone = JSON.parse(bridge.phoneCalendar(14)); } catch (_) { return cal; }
  if (!phone) return cal;
  if (!phone.granted) {
    if (!localStorage.getItem(ASKED) && bridge.askPhoneCalendar) { localStorage.setItem(ASKED, '1'); bridge.askPhoneCalendar(); }
    return cal;
  }
  const base = cal || { updated: phone.events.length ? Date.now() : 0, events: [] };
  const seen = new Set((base.events || []).map((e) => e.title + '|' + e.start));
  // also once across the phone's own calendars (two accounts with the same holidays calendar)
  const extra = (phone.events || []).filter((e) => { const k = e.title + '|' + e.start; if (seen.has(k)) return false; seen.add(k); return true; });
  return { ...base, events: [...(base.events || []), ...extra] };
}

// ---- meeting reminders: a notification on the panel a few minutes before each timed event of the phone's calendars.
// Reads the phone directly, so it works with the computer off. The agent's own "calendar-soon" rule only sees its ICS
// feeds, so the two never remind of the same event twice unless a calendar is set up in both places.
const LEAD_MIN = 5;
const SHOWN = 'phoneCalendarReminded';

export function phoneReminders(bridge, notify, lead = LEAD_MIN) {
  if (!bridge?.phoneCalendar) return null;
  let shown;
  try { shown = JSON.parse(localStorage.getItem(SHOWN) || '[]'); } catch (_) { shown = []; }
  const hm = (ms) => new Date(ms).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  const tick = () => {
    let phone;
    try { phone = JSON.parse(bridge.phoneCalendar(1)); } catch (_) { return; }
    if (!phone?.granted) return;
    const now = Date.now();
    for (const e of phone.events || []) {
      if (e.allDay || e.start <= now || e.start - now > lead * 60_000) continue;
      const key = e.title + '|' + e.start;
      if (shown.includes(key)) continue;
      shown = [key, ...shown].slice(0, 50);
      localStorage.setItem(SHOWN, JSON.stringify(shown));
      const m = Math.max(1, Math.round((e.start - now) / 60_000));
      notify({
        title: '⏰ ' + e.title,
        text: `Começa em ${m} min · ${hm(e.start)}` + (e.location ? ` · ${e.location}` : ''),
        level: 'warn', wake: true, sound: true, seconds: 60,
      });
    }
  };
  // the first check waits for the panel to finish starting (the notification needs its settings and screen)
  setTimeout(tick, 5_000);
  return setInterval(tick, 20_000);
}
