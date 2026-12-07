package net.oxog.phonebox.deskpanel

import android.Manifest
import android.app.Activity
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.provider.CalendarContract.Attendees
import android.provider.CalendarContract.Events
import android.provider.CalendarContract.Instances
import org.json.JSONArray
import org.json.JSONObject

/**
 * Personal build: the calendars synced to the phone itself (Settings › Accounts), for the Agenda widgets. Reads only the
 * next days from the system's calendar store: title, times, place, calendar name and colour. Nothing leaves the phone;
 * the panel merges these events with the agent's ICS feeds.
 */
object PhoneCalendar {
    const val PERMISSION_REQUEST = 4317
    private const val MAX_EVENTS = 300

    // below Android 6 the permission is granted when the app is installed
    fun granted(context: Context): Boolean = Build.VERSION.SDK_INT < 23 ||
        context.checkSelfPermission(Manifest.permission.READ_CALENDAR) == PackageManager.PERMISSION_GRANTED

    fun ask(activity: Activity) {
        if (Build.VERSION.SDK_INT >= 23 && !granted(activity))
            activity.requestPermissions(arrayOf(Manifest.permission.READ_CALENDAR), PERMISSION_REQUEST)
    }

    /** {"granted":bool,"events":[{start,end,title,location,allDay,calendar,color}]}; all-day times are UTC midnights. */
    fun events(context: Context, days: Int): String {
        val out = JSONObject()
        if (!granted(context)) return out.put("granted", false).put("events", JSONArray()).toString()
        val events = JSONArray()
        val now = System.currentTimeMillis()
        // from a day back, so an all-day event of today (UTC midnight, east or west of us) is not missed
        val begin = now - 86_400_000L
        val end = now + days.coerceIn(1, 14) * 86_400_000L + 86_400_000L
        val uri = Instances.CONTENT_URI.buildUpon().also {
            ContentUris.appendId(it, begin)
            ContentUris.appendId(it, end)
        }.build()
        val columns = arrayOf(
            Instances.BEGIN, Instances.END, Instances.TITLE, Instances.EVENT_LOCATION, Instances.ALL_DAY,
            Instances.CALENDAR_DISPLAY_NAME, Instances.DISPLAY_COLOR, Instances.SELF_ATTENDEE_STATUS, Instances.STATUS)
        try {
            context.contentResolver.query(uri, columns, "${Instances.VISIBLE} = 1", null, "${Instances.BEGIN} ASC")?.use { c ->
                while (c.moveToNext() && events.length() < MAX_EVENTS) {
                    if (!c.isNull(8) && c.getInt(8) == Events.STATUS_CANCELED) continue
                    if (!c.isNull(7) && c.getInt(7) == Attendees.ATTENDEE_STATUS_DECLINED) continue
                    val e = JSONObject()
                        .put("start", c.getLong(0))
                        .put("end", if (c.isNull(1)) c.getLong(0) else c.getLong(1))
                        .put("title", c.getString(2)?.takeIf { it.isNotBlank() } ?: "(sem título)")
                        .put("allDay", c.getInt(4) == 1)
                        .put("calendar", c.getString(5) ?: "")
                        .put("color", String.format("#%06X", c.getInt(6) and 0xFFFFFF))
                        .put("source", "phone")
                    c.getString(3)?.takeIf { it.isNotBlank() }?.let { e.put("location", it) }
                    events.put(e)
                }
            }
        } catch (_: Exception) {
            // a provider that refuses or is missing: show what the agent has
        }
        return out.put("granted", true).put("events", events).toString()
    }
}
