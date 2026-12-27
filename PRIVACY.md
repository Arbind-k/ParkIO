# Privacy and local operation

The standard launch serves the app on the same computer. No accounts, analytics beacons, remote geocoding or automatic external requests are needed. The development server has no authentication or TLS. Keep it bound to loopback.

## Location and links

Geolocation runs after the user selects a location control. Permission can be denied. A location can set the destination or provide a separate driving origin. The browser sends selected coordinates to the local search engine. Road matches can remain in bounded process memory until eviction or restart. The server suppresses access logs and sends no-store and no-referrer headers. It does not persist a trip database.

GPS destinations are excluded from recents and direct sharing. A separate driving origin lives in memory. Explicitly saving a favourite or timer stores its relevant coordinates. A typed address or manually selected pin may still be sensitive. Check the proposed share link before copying. It contains trip parameters in the URL fragment and can appear in clipboard or browser history. ParkIO validates the fragment, consumes it and removes it from the address bar. The recipient must have a compatible service at the same origin.

Opening external directions discloses route endpoints to the selected provider. Source pages, community links and outside search pages also leave the local app. Providers can apply their own privacy and location settings. Reference formats are [Apple Maps](https://developer.apple.com/library/archive/featuredarticles/iPhoneURLScheme_Reference/MapLinks/MapLinks.html), [Google Maps](https://developers.google.com/maps/documentation/urls/get-started) and [Waze](https://developers.google.com/waze/deeplinks).

## What remains in this browser

| Local key under `parkio:v1:` | Contents and deletion |
| --- | --- |
| theme, preferences | Appearance and ranking settings. Change with Tools or Filters. |
| recent, favourites | Up to six recent destinations and 60 named favourites. Remove one or clear each list under Saved. |
| session | Active parking coordinates, original destination, timer, estimate, comparison, reminders and optional private details. Discard without recording or end the session. |
| history | Completed visit ID, name, month, duration, walk, estimate, comparison, savings and optional payment. Clear under My parking. No stall or personal note is copied. |
| reports | Up to 100 private structured notes with location, category, timestamp, expiry and review state. Review or remove under Tools. Expired items are discarded when read. |

Browser storage is per origin, visible to people with access to the browser profile and subject to browser deletion. Use **Tools → Clear local data** to remove the seven keys. This also ends an active timer. Browser notification permissions are controlled in site settings. Browser alerts are optional, may appear on a lock screen and require explicit consent.

## Reports and photos

Availability, full and leaving reports expire after 15 minutes. Other categories expire after 24 hours. The local form accepts at most five reports per minute, rejects the same location/category within five minutes, and allows 120 characters of additional detail. These are local safeguards. A shared service requires authenticated moderation, server-side controls, appeal and deletion procedures, consent, expiry enforcement and independent verification. A local review never updates an official rate or a model.

Photo OCR is off by default. On an enabled loopback service, the browser reduces the selected image to metadata-free grayscale pixels. Tesseract processes the raster via standard input. No photo record is written by ParkIO. The text can be corrected before comparison. Avoid identifiable people or licence plates. The app cannot resolve all arrows, combinations of signs, temporary orders, permit exceptions or legal questions.

Keep authorized calendar, observation and model files outside version control. Offline research produces local artifacts that the operator must protect, retain and delete under the source agreement. No personal browser data is exported automatically.
