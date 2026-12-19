# Decisions

Technical calls made while working the queue, with the reason. Reversible calls
land here; anything about product direction, money or the owner's data goes to
`QUESTIONS.md` instead and the loop moves on.

## 2026-10-17 — Android app shape

**Thin Capacitor client over `server.url`, not a bundled SPA.**
TWA/Bubblewrap needs HTTPS plus Digital Asset Links, which a plain-HTTP LAN
server cannot provide. Bundling the SPA locally would put the WebView on a
different origin from the API, which breaks Flask-Login's session cookie
(`SameSite=Lax` is not sent cross-site) and needs either `SameSite=None; Secure`
(TLS) or token auth. Loading the app *from* the server keeps one origin: cookies,
CORS, `/uploads` and every relative photo URL keep working unchanged. Cost: the
app needs the server reachable. Accepted by the owner as "thin is fine for now".

**App id `dev.awefit.app`, label `AweFit`.** Owner's requirement: no personal
name in the id. The id is permanent once installed.

**Updates over the LAN as a served APK**, not adb/USB: the owner's daily driver.
Requires a stable keystore (same key or Android refuses the in-place update) and
a strictly increasing `versionCode`.

**Tailscale HTTPS for the server address.** The LAN IP is DHCP, so a baked-in
`ANDROID_SERVER_URL` would rot. The `.ts.net` name is stable and gives a real
certificate, which also keeps the door open for a TWA later.

## 2026-10-17 — Autonomy

**Port AweCraft's `tasks.py` toolkit verbatim** (single-writer YAML registry,
flock, atomic replace, queue as the work order), with `FF-NNNN` ids. It is
already tested and battle-scarred; inventing a second format buys nothing.

**No `docs/autonomy/STOP` file.** The owner does not want it. Stopping is a
decision: finish the ticket in hand, then report — no new ticket is started.

**Automerge into `master` on green gates**, per the owner's standing rule that
merged branches are deleted without asking. Feature branch per ticket, merge,
delete locally and on origin.

**No round limit.** The queue is the budget. A round ends on merge or on park.

**Verify on a throwaway server, deploy through a sudoers drop-in.** `sudo` on
this host requires interactive auth, so an unattended round cannot restart
`fitnessfriend.service` by default. `scripts/gates.sh smoke` therefore boots its
own gunicorn against a *copy* of the database on a free port. Production is
flipped only through the passwordless rule in
`scripts/sudoers.d/fitnessfriend-agents` (installed once by the owner).

**`TODO.md` is the owner's inbox, the registry is the work order.** `TODO.md` is
gitignored, so it cannot be the durable queue; its open items were filed as
tickets. New items may be filed either way, but only the registry is worked.

## 2026-10-17 — Capacitor 8, not 7

`npm view` put `@capacitor/core` at **8.5.3**, so the Android track targets
Capacitor 8 rather than the 7 planned from the earlier search result. That moves
the native floor:

| | Capacitor 7 | **Capacitor 8 (chosen)** |
| --- | --- | --- |
| JDK | 21 | 21 |
| compileSdk / targetSdk | 35 | **36** |
| minSdk | 23 | 24 |
| AGP / Gradle | 8.7.2 / 8.11.1 | 8.13.0 / 8.14.3 |

Consequences recorded now so a later round does not rediscover them:

- `scripts/android-toolchain.sh` installs **platform 36 + build-tools 36.0.0**
  (35 is still on disk from the first pass and stays — it costs 200 MB and
  removes a whole class of "why does the build want a different SDK" detours).
- Capacitor 8 folds status-bar and edge-to-edge handling into a built-in
  `SystemBars` plugin with an `insetsHandling` option (`native` / `css` /
  `disable`) and `initialViewportFitValueHint`. FF-0007 should configure that
  first and only fall back to `@capacitor/status-bar` if v8's own handling is
  not enough — the old plugin is a second mechanism for the same job.
- Capacitor can sign the release build itself through
  `android.buildOptions` (`keystorePath`, `keystoreAlias`, `releaseType: 'APK'`,
  `signingType: 'apksigner'`), so FF-0005 does not need to hand-edit
  `signingConfigs` in Gradle unless that proves awkward.

`server.url` and `server.cleartext` are documented as "not intended for
production" because their usual consumer is live-reload. A deliberately thin
client loading the real app from the owner's server is the accepted v1 shape
(see the entry above); the warning is about intent, not capability.

## 2026-10-17 — Icon: hand-drawn glyph, no font

The AF monogram is built from `<polygon>`/`<rect>` geometry, not `<text>`: sharp
(libvips) has no guaranteed font stack on this host, so a text glyph would render
differently on another machine — or silently render nothing at all — and the
launcher icon is not something to discover broken on the device.

The A is two outlined legs with **horizontal** tops plus a crossbar. A stroked
apex was tried first and rejected twice: a joined path throws a miter spike, and
two butt-capped strokes meet in a V notch because each cap is perpendicular to
its own leg. Filled polygons give a flat apex and a clean counter.

`frontend/assets/*.svg` are the only source. `node scripts/render-icons.mjs`
rasterises them into `assets/*.png` (Capacitor's inputs) and `public/icons/*.png`
(the web manifest's), then `npx capacitor-assets generate --android` writes the
mipmaps and every splash density (74 files, 783 KB).

## 2026-10-17 — PWA manifest by hand, and no service worker

The web app's PWA was broken in three ways: `index.html` pointed at `/vite.svg`
and `/icons/icon-192x192.png`, neither of which existed, and `vite-plugin-pwa`
was a devDependency whose `VitePWA` import was never added to the plugin list.

Fixed with a hand-written `public/manifest.json` and real PNG icons — **not** by
wiring `vite-plugin-pwa`, which was then removed along with its unused import.

Reason: the plugin's value is its service worker, and a service worker on a
self-hosted app whose static bundle is replaced on every deploy is a machine for
"why is my change not showing up". AweFit is a thin client that loads the app
from the server anyway, so offline caching underneath it buys nothing and
threatens cache-staleness bugs on a live app. The manifest alone gives the icon,
name and standalone display that were actually missing.

## 2026-10-17 — Barcode lookup: local first, OpenFoodFacts second, cached

**Lookup happens on the server, not in the WebView.** One HTTP client, one place
for a user agent and a timeout, no dependence on a third party's CORS policy, and
a phone that never has to hold an API key. The route is the only thing the app
talks to.

**Local foods win.** A barcode already in the user's own food list answers
instantly and works offline. Only a miss goes to OpenFoodFacts, and a hit there is
**saved as a Food row for that user**: the second scan is local, the product turns
up in search, and the cache is the same table the rest of the app already reads.
One row per (user, barcode), which keeps two users' copies independent.

**Failure has three different meanings** and the client shows three different
messages: 400 for a code that is not 6–14 digits, 404 for "we don't know this
product" (try manual entry), 503 for "the lookup service is unreachable" (try
again). A dead third party must not look like a broken app, so an unreachable
OpenFoodFacts is never a 500.

**A product with no usable energy data is rejected**, not stored. OpenFoodFacts is
crowd-sourced: a 0 kcal row would silently log nothing and poison search results.
"No calories" is treated as "not found".

## 2026-10-17 — Camera scanning split out of FF-0014 into FF-0030

The lookup and the camera are different risks. The lookup is testable here; the
camera is not — a WebView scanner has to be judged on the actual phone, and the
two candidate approaches differ a lot:

- `@capacitor-mlkit/barcode-scanning`: a real native scanner sheet, reliable, but
  adds MLKit to the APK and leans on Play Services.
- `jsQR`/`zxing-js` over `getUserMedia`: keeps the APK small, but lives or dies on
  Capacitor granting CAMERA to the WebView — which has to be verified on the
  device, not assumed.

Shipping a typed code first means the feature is usable now, FF-0030 has a
decoded-code destination already built, and the camera decision gets made with a
phone in hand.

## 2026-10-17 — Camera scanning needs HTTPS (or a native plugin), so FF-0030 is parked

Measured, not assumed — a headless Chromium probe against the two addresses the
app actually uses:

| Origin | `isSecureContext` | `navigator.mediaDevices` |
| --- | --- | --- |
| `http://127.0.0.1:5001` | true (localhost is exempt) | present |
| `http://192.168.0.224:5001` | **false** | **undefined** |

AweFit loads the server by its LAN/Tailscale address, so a `getUserMedia` +
`jsQR` scanner would find `navigator.mediaDevices === undefined` and could never
open the camera — and testing it on `localhost` would hide that completely. That
makes the HTTPS work (FF-0008, blocked on the Tailscale Serve switch) a
**prerequisite** for the web-style scanner, and the native MLKit plugin the only
option that works over plain HTTP.

Parked rather than guessed: the MLKit route needs a device to verify (camera
permission, the scanner sheet, Play Services availability, +APK size), and its
alternatives are the kind of choice that should be made with the phone in hand.
FF-0014's typed code keeps the feature usable meanwhile.

## 2026-10-17 — A goal the user sets by hand must not be recalculated away

`PUT /api/auth/profile` recalculates `daily_calorie_goal` from BMR/TDEE whenever
any profile field changes and the profile is complete. Adding an editable goal on
top of that would have made it a lie: set 2350 today, correct your height
tomorrow, and the number silently changes.

So the column gains a companion flag, `calorie_goal_manual` (migration
`d6dc0a74684b`, default false — every existing row was derived, so false is
correct). A manual goal survives recalculation; `recalculate_user_calories` still
returns BMR/TDEE, which describe the body rather than the target. Sending
`calorie_goal_manual: false` hands control back to the calculation, which is what
the "use the calculated goal instead" action does.

Range is 500–10,000 kcal, enforced server-side with the constants in
`app/config.py`. Wide enough for a cut or a bulk, narrow enough that a stray
`20000` is rejected instead of quietly becoming the daily target.

Also fixed while here: the PUT answered `calorie_goal` while the GET answered
`daily_calorie_goal`, so no client could compare the two payloads. The PUT now
returns both keys.

## 2026-10-17 — Quick-add logs into a guessed meal, not a chosen one

FF-0018 asks for a "+" on recent foods that logs "to the currently selected
meal". There is no such selection when the screen is opened from the tab bar, so
the meal comes from two places, in order:

1. `?meal=` in the URL — the diary already links to Add Food per meal section
   (`/food/log?meal=lunch`), and that link was being ignored entirely.
2. Otherwise the clock: breakfast before 11, lunch before 16, dinner before 21,
   snack otherwise (and for 00:00–04:00).

One tap beat one dialog: guessing from the clock is fewer taps than asking, and a
wrong guess is a correction the diary already supports in two taps. The same meal
is now also passed on to the serving form when the row itself is tapped, so the
two paths agree.

The quick-add logs exactly **one serving** of the food's own nutrition — it is the
"same as last time" shortcut, and anything else goes through the serving form.

## 2026-10-17 — The add flow carries its own return path

Finishing a quick add used to land on `/food/log` — the search screen — no matter
where the flow started, so logging lunch from the diary put you back at a search
box. The origin now travels with the flow in **router location state**
(`{ returnTo }`), set by whoever opens it (the diary sets `/food/daily`) and
forwarded by each screen in turn.

`resolveReturnTo` validates it rather than trusting it: only in-app absolute
paths, and never anything inside the add flow itself (`/food/log*`,
`/food/photo-log`, `/food/barcode`), because returning into the form you just
submitted is worse than the old behaviour. With no recorded origin — entering
from the tab bar — it falls back to `/dashboard`, which is what the ticket asked
for ("the last non-Add Food page, or home if none exists").

Location state rather than a query parameter: it never ends up in the URL bar, so
it cannot be shared, bookmarked or replayed into a redirect after the fact.

## 2026-10-17 — The TODO backlog had drifted; six items were already shipped

FF-0012, FF-0015, FF-0020, FF-0022, FF-0023, FF-0024 and FF-0025 all turned out to
be implemented already. Each was filed from `TODO.md`, which is gitignored and
had not been reconciled with the code since the screens it describes were
rewritten (the chart components, the add-flow bar, the profile sheet).

Rather than keep discovering that one ticket per round, the remaining
TODO-derived queue was audited in a single pass. Outcome:

| Already shipped | Genuinely missing |
| --- | --- |
| chart order (0012), add-menu order (0015), Quick Add bar (0020), height field (0022), BMR/TDEE (0023), weekly goal → daily target (0024), weekly goal setting (0025) | goal ETA (0026), Then & Now (0027), timelapse (0028), serving amounts on diary rows (0029), the stale `/food` page (0031) |

The audit cost was one round; the three cancelled-here tickets would have cost
three. Each keeps a test that pins the behaviour, so "already done" is evidence
rather than an opinion, and `TODO.md` is no longer treated as a work list: the
registry is.

## 2026-10-17 — A goal date is projected from the trend, and withheld when unknown

FF-0026 asks for an ETA under "Distance to Goal". Two ways to compute it, and the
choice matters because a wrong date here is worse than no date — it is the number
a user plans around.

**The logged trend comes first** (`src/utils/goalEta.ts`): a least-squares slope
over the last 28 days of weigh-ins, requiring at least three points across at
least seven days. A single week's difference is noise (water, salt, time of day),
which is why the ticket says "not a single week".

**The configured weekly goal is the fallback**, used when the trend is flat
(|rate| < 0.2 lb/week), too short, or moving away from the goal. The UI labels
which source was used — "(your trend)" or "(your goal)" — because those are
different claims.

**Nothing is shown** when the goal is already met, when there is no goal weight,
or when the projection is more than two years out. A date invented from a flat
trend is confident nonsense; an empty space is honest.

Computed on the client rather than in the API because the Progress page already
holds every weigh-in it needs: another endpoint would be a round trip to
recompute what is on screen.

## 2026-10-17 — Camera scanning is jsQR, and only because the origin is HTTPS

Once Tailscale Serve was enabled, the app's origin became
`https://home-server-1.tail96ee52.ts.net`, and the blocker recorded in the audit
disappeared: measured in Chromium against that URL, `isSecureContext` is `true`,
`navigator.mediaDevices` is an object and `getUserMedia` is a function. Over the
plain-HTTP LAN address all three were the opposite.

So route 1 from QUESTIONS Q3 was taken: **scan inside the WebView with jsQR**, no
native plugin, no Play Services dependency, no extra APK weight.

`jsQR` rather than the Barcode Detection API even though Chrome exposes that API
on Android: it is **not** exposed inside an Android WebView, which is the only
place this app actually runs. A decoder that works in Chrome on the desktop and
silently fails on the phone would be the worst outcome, and jsQR is pure
JavaScript so it behaves identically everywhere.

The typed field from FF-0014 stays, both because a damaged or curved label is the
normal case in a kitchen and because it is the fallback when the camera is refused.
The sheet now opens on the camera and offers "Type the barcode instead".

Decoding is throttled to ~8 frames/second (`DECODE_INTERVAL_MS = 120`), stops at
the first successful read, buzzes once for feedback, and always releases the
camera tracks on unmount — a scanner that keeps the camera warm after the sheet
closes is a battery complaint waiting to happen.

## 2026-10-17 — The Android build defaults to the HTTPS origin

`https://home-server-1.tail96ee52.ts.net` is now the baked-in default server for
AweFit (FF-0008), for three reasons in order of weight: it is a **secure context**
(the camera scanner cannot open the camera without one), the certificate is
publicly trusted so the WebView needs no exception, and the name is stable where
the LAN address is DHCP.

`cleartext` is now derived from the URL scheme rather than hardcoded, so an HTTPS
build carries `cleartext: false` and a LAN test build keeps working.

**Trap found while doing it:** the default lived in two places — `capacitor.config.ts`
*and* `scripts/build-android.sh`, which exports its own fallback. The first rebuild
shipped 0.1.3 still pointing at `http://100.84.29.20:5001` because the script's
value wins. Both now hold the HTTPS default with a comment pointing at the other,
and the script warns loudly when it bakes a cleartext URL. Verify the result by
reading `assets/capacitor.config.json` out of the APK, not by trusting the build
log.

`SESSION_COOKIE_SECURE=true` goes in `.env` (not in the config class) because it is
a property of *this deployment*, not of the code: a plain-HTTP dev host must still
be able to log in. The consequence is recorded in `AGENTS.md` — the cookie stops
travelling to the LAN address, so `http://192.168.0.224:5001` can no longer log in.

## 2026-10-17 — The task board is AweCraft's board, not a page in the app

The queue needed a UI. Three options were on the table — a `/queue` route inside
the Flask app, a generated static HTML file, or AweCraft's standalone board — and
the board won because it already exists, is already trusted, and keeps developer
tooling out of the product app.

Ported as-is (renderer + stdlib server, no build step, no dependency). Three
adaptations:

1. **No per-ticket artifacts.** AweCraft links `tasks/<id>/spec.html`, results
   HTML and PNG galleries; FitnessFriend tickets are flat registry entries, so the
   folder links and the `/tasks/<id>/...` static route were removed rather than
   left pointing at nothing.
2. **Port 5181**, because AweCraft's board owns 5180.
3. **Narrow-screen CSS.** The relationship tables in AweCraft break `AC-0445` and
   `in-progress` across lines at 390 px. Since this board is read mostly on a
   phone, the id and status cells got hooks and a `nowrap` rule.

**No auth, by explicit owner choice**, matching AweCraft: readable and editable by
any device on the LAN or tailnet. That is a deliberate posture, not an oversight —
and it means ticket notes are network-visible, which `tasks/AGENTS.md` says out
loud.

The board and the CLI sharing one mutation layer is what forced FF-0034: the
library could reorder the queue while the CLI could not, so the board would have
been strictly more capable than the command line. Both now cover the same ground.

## 2026-10-17 — The app shell owns the viewport height, pages do not

Short pages could be scrolled by 136px into empty space. Measured at 390×844:
`/dashboard` and `/food/daily` reported `scrollHeight` 980 against
`innerHeight` 844 — and `main` computed `padding-top: 56px` + `padding-bottom:
80px`, exactly that 136px.

The cause is two rules that are each reasonable alone: the shell pads its content
by the header and bottom-nav heights (plus safe-area insets), and the pages inside
it declared `min-h-screen`. `100vh` inside a padded container means the document is
a full viewport *plus* the padding before any content is counted, so the page is
always slightly taller than the screen.

So responsibility is now explicit: **`Layout.tsx` owns the viewport height** (a
flex column at `min-h-[100svh]`, with `main` as `flex-1`) and pages rendered inside
it must not set `min-h-screen`. Auth pages sit outside the shell and keep theirs.

`100svh` rather than `100vh` in `index.css` and the shell, because in a phone
browser `100vh` is the *largest* viewport: laying out against it is scrollable the
whole time a URL bar is visible, which would reintroduce the same overshoot in the
browser even though the WebView is stable.

`scripts/gates.sh` gains a `layout` gate that fails when a file under
`frontend/src/pages` (excluding `pages/Auth/`) claims the viewport height — the
contract is easy to break again by habit, and the failure mode is a subtle scroll
jitter rather than something a test would otherwise catch.

**The gate must match both spellings.** The first version only looked for the
Tailwind class, and Progress shipped the same bug as an inline
`style={{ minHeight: '100vh' }}` — invisible to a class-based grep, and the one
screen still scrolling after the "fix" (FF-0052). It now matches the class *and*
inline `minHeight`/`height` of `100vh`/`100svh`, and both probes were confirmed to
fail the gate.

Also settled there: a page's own bottom padding must not duplicate the shell's
80px bottom-nav clearance. Two pages carried it (`pb-20`, `pb-32`), which is extra
scrollable emptiness on top of the shell's. The 36px still reported by
`/weight/log` is *not* that — it is the clearance that lets the submit button
scroll out from behind the fixed nav, and removing it would strand the button
under the bar.

## 2026-10-17 — Complete Diary copies MyFitnessPal's rules, including the ones that say no

Researched from MyFitnessPal's own help centre (article 360032624131, "How does
the Complete This Entry or Finish logging for today feature work?", updated
2026-10-10) rather than from memory, because the details that matter are the
cautious ones:

- The projection is **five weeks**: 35 days of "just like today", from the
  current weight. Framed as motivational, not predictive — MFP says the same.
- **Under-eating thresholds are gender-specific.** At/above 1200 kcal (women) or
  1500 (men) the projection is shown plainly. Between 1000–1199 / 1200–1499 it is
  shown **with** an under-eating warning. Below 1000 / 1200 the warning replaces
  the projection.
- Completing is **not required** for the logging streak, and you can keep logging
  afterwards and complete again.

AweFit keeps all three. `evaluate_intake` holds the bands in one place, and
`build_completion` withholds `change_lbs` — rather than clamping it — whenever the
number would be misleading: nothing logged, intake below the threshold, or a
profile missing age/height/weight/activity so TDEE cannot be computed. A wrong
projection is worse than an absent one; the UI shows the reason in the same slot
the number would occupy.

Two deliberate departures:

- **Unknown gender raises no warning.** There is no honest basis for picking a
  gender-specific threshold, so we do not guess one.
- **The completion is persisted** (`diary_completions`, one row per user per day)
  so the diary can show that a day was finished and the app can count consecutive
  completions. MFP's completion is largely a window; ours is a record. Re-completing
  updates the row, matching MFP's "carry on logging and complete again".

Deferred on purpose: sharing a day (MFP offers it), and any tie between completion
and a logging streak — MFP explicitly says those are separate, and inventing a
coupling would make the app nag about a thing that does not matter.

## 2026-10-17 — Notifications are local and device-owned, not pushed

Asked whether this app can send notifications, the honest answer needed three
options separated, because only one is open to us:

- **Local notifications** (`@capacitor/local-notifications`): the device schedules
  its own. No server, no third party, nothing to leak. This is what AweFit uses.
- **Web Push**: impossible here. Android's WebView has no Push API and no service
  worker, so the web app cannot notify through the browser on Android at all.
- **FCM push**: would work, but buys only one capability — the *server* initiating
  a message — at the cost of a Firebase project, `google-services.json`, a server
  key and an external dependency. Deferred until something actually needs it.

So reminders live where the schedule does: `localStorage` under `awefit.reminders`,
rescheduled idempotently whenever the app starts. Fixed notification ids (1001–1003,
1010) mean re-applying replaces rather than duplicates, which is what makes "just
run it on every launch" safe. The plugin also ships a
`LocalNotificationRestoreReceiver`, so a phone reboot restores alarms on its own;
ours is belt and braces.

Two consequences accepted deliberately:

- **Nothing syncs.** Reinstalling the app loses the settings — they are on the
  phone, not the account. That is the same trade as the schedule itself.
- **The JS is newer than the APK.** Same chicken-and-egg as the update button: the
  code is served from the server, the plugin lives in the binary. An older install
  gets `'unsupported'` and a line telling the user to install the latest, never a
  switch that silently does nothing.

## 2026-10-17 — Android needs to be *told* about the camera, twice

"Take photo" behaved like "Choose from library". The button was fine and so was the
JS; two manifest omissions were hiding it, and neither is visible from the web side.

**Package visibility (Android 11+).** Capacitor's `showImageCapturePicker` refuses
to launch the capture intent when
`takePictureIntent.resolveActivity(packageManager)` returns null, and under package
visibility filtering that is null unless the app declares a `<queries>` element for
the intent. It then logs "Media capture intent could not be launched. Falling back
to default file picker" and opens the gallery — a silent downgrade, indistinguishable
from a working gallery button. A `<queries>` block for `android.media.action.IMAGE_CAPTURE`
(and `GET_CONTENT` for `image/*`) fixes it. Note the `<queries>` element is only
about *visibility for resolution*; it grants nothing.

**The CAMERA permission.** Capacitor's `onPermissionRequest` translates
`webkit.resource.VIDEO_CAPTURE` into a request for `Manifest.permission.CAMERA` and
`request.deny()`s when that fails — so without the permission declared, `getUserMedia`
cannot work at all. That means the barcode scanner (FF-0030) was broken for a reason
no amount of host-side testing could reveal: the permission was never in the manifest,
so the OS denied the request instantly.

Rule for this project: **anything the WebView asks the OS for must exist in
`android/app/src/main/AndroidManifest.xml`, and anything resolved rather than started
implicitly needs a `<queries>` entry too.** Verify in the built artifact with
`aapt2 dump permissions` and `aapt2 dump xmltree --file AndroidManifest.xml`, not
from the Gradle log, because both failures produce a working-looking app.

## 2026-10-17 — A QR decoder cannot read a product barcode

The scanner opened the camera and never recognised anything. It decoded with
**jsQR**, a QR-only library: product barcodes are 1D (EAN-13, UPC-A, Code-128), so
jsQR returned `null` for every packet on the shelf regardless of framing. Proved
rather than assumed — a hand-built, checksum-correct EAN-13 module pattern
(`3017620422003`) decodes to the right digits through ZXing, and the identical pixel
buffer returns `null` from jsQR.

`@zxing/library` replaces it outright (it reads 1D and 2D), restricted to EAN-13,
EAN-8, UPC-A, UPC-E, Code-128, Code-39, ITF and QR. jsQR is gone from the bundle.

**The trap worth remembering:** ZXing's `RGBLuminanceSource` only unpacks pixels when
`BYTES_PER_ELEMENT === 4` (an `Int32Array`). Hand it a canvas `Uint8ClampedArray` of
RGBA and it treats every *byte* as a pixel — the image is noise and every frame fails
to decode, with no error anywhere. My own first probe failed for exactly this reason.
`toLuminance()` now does the conversion explicitly, and a real bitmap decode is a
unit test rather than something only a phone could check.

**A UPC-A is an EAN-13 with a leading zero**, and ZXing reports a leading-zero
EAN-13 as UPC-A — discovered by the test, not by reasoning. So the server canonicalises
12-digit codes to 13 digits, stores that form, and searches both: one product stays
one row, and a row cached before this existed is still found.

## 2026-10-17 — Nutrition is stored per serving, and the label must agree

Scanned products read several times too high (the owner's peanuts were 536 kcal for a
28 g serving; real value ~150). `parse_product` read OpenFoodFacts' **per-100g**
nutriments and attached the product's `serving_size` label to them, so a 100 g figure
wore a serving label. `Coffee mate` — a 2 g serving — was 50× out.

Three sources of truth, in order, and the label always matches the numbers:

1. **OFF's own per-serving fields** (`energy-kcal_serving`, `proteins_serving`, …)
   when published. Authoritative: OFF already knows the serving mass and its own
   rounding. Verified against the live API — crisps at 536 kcal/100 g and 152 kcal
   per 28.349 g portion, which our arithmetic also produced.
2. **Scale per-100g by the serving mass**, from `serving_quantity` or a mass parsed
   out of `serving_size` (`15 g`, `250ml`, `1.5 oz`). A mass is required; "1 cup" or
   "1 bar" cannot be converted without inventing a density, and guessing is the bug.
3. **Keep per-100g numbers and label them `100 g`.** Honest and unscaled beats
   confident and wrong.

Consequences worth stating plainly:

- **The cache serves stale numbers forever.** A `Food` row cached from a barcode is
  never refreshed, which is what makes scanning instant and offline-capable — and it
  is why fixing the parser does not fix rows already written.
  `scripts/refresh-barcode-foods.py` re-reads them (`--apply` to write). The owner's
  four affected rows were products they never logged, so they were deleted instead.
- **`food_logs` are not rewritten.** A logged entry records what was believed at the
  time; correcting history is a different decision from correcting a lookup.

## 2026-10-17 — Deleting a custom food detaches diary entries, it never deletes them

The Custom Foods trash can called `DELETE /api/food/<id>`, which **did not exist** — the
route only ever had DELETE for food *logs* — so deleting a custom food did nothing at
all, and the failure was invisible because the toast read `.message` while the API
returns `.error`.

The interesting part was the semantics, decided deliberately rather than by accident.
A `food_logs` row copies its own name, calories and macros at the time of logging, so
a food and its entries are already loosely coupled in that direction — and
`delete_food_log` already prunes an orphaned food by name, so the pair is symmetric.

Options weighed: **detach** (keep the entries, drop the link), **refuse** while entries
exist, **cascade** delete the entries, **archive** the food. Chosen: **detach**,
because a tidy-up of the food list must never quietly change what your diary says you
ate, and because it is the only option that neither destroys history nor blocks
cleanup. The response carries `logs_kept`, and the toast says
"Food deleted — 3 diary entries kept their own values", so the outcome is stated
rather than left to be noticed.

Ownership rules keep the answer honest: another user's food, or a shared
`user_id IS NULL` food, returns the *same* 404 as one that does not exist, so
ownership cannot be probed. The shared foods stay; only your own are deletable.

## 2026-10-17 — Closing the diary is a finish line, so the payoff lives on the diary

The completion modal was a dead end: the projection appeared once, inside a window
that then closed, and nothing accumulated. The owner asked for streaks and for the
closed state to be part of the diary itself — explicitly to make closing feel like
something you protect rather than a button you press and forget.

Three decisions:

**The projection moved under the goal / food / exercise line.** That is where the eye
already is when someone is deciding whether to add one more thing, and it is the one
place where "if every day were like today" can argue against eating more. It renders
from the load request — `GET /api/food/diary/completion` now returns the whole closed
summary rather than just totals — so no second round trip and no flash of empty panel.

**Reopen lives inside the closed panel, and the bottom row is gone.** One way out, in
the place that says the day is closed. The old bottom "Diary complete / Undo" row
disappeared entirely: two ways to undo one action is how a finish line stops feeling
like one.

**Two streaks, counting differently on purpose.** `closed_days` counts consecutive
closed days whatever you ate; `within_goal_days` counts consecutive closed days whose
intake was above zero and at most 10% over the goal (so under-goal always counts).
Both use *current-run* semantics: count back from the most recent qualifying day, and
return 0 once that day is older than yesterday — a broken streak must read as broken,
not as yesterday's total stuck on screen forever.

One deliberate asymmetry, found by writing the test: if you close today **over** goal
after two days on target, the on-target streak shows **2**, not 0. Reporting 0 would
erase a real achievement the moment someone goes over, which is precisely the moment
they are most likely to abandon the app. The run ended yesterday, and yesterday still
counts as current. The closed-day counter keeps counting either way — that difference
is what the two numbers are for.

The modal still celebrates (it is the moment of closure) and now shows both counters,
but it is bound to the act of closing: revisiting an already-closed diary shows the
panel, not the modal.

## 2026-10-17 — Weekday numbering: JS counts from Sunday 0, Capacitor from Sunday 1

A "Monday" weigh-in reminder arrived on Sunday morning, and would have arrived every
morning, for two reasons at once:

1. `buildSchedule` **never put `weekday` in the schedule**. Capacitor's `ScheduleOn`
   treats `{ hour, minute }` with `repeats: true` as *daily*, so the weekly reminder
   was really a daily one. The meal reminders are mean to be daily, which is why the
   omission was invisible there and only surfaced on the weigh-in.
2. Even once added, the two numberings differ: `Date.getDay()` is Sunday = 0 …
   Saturday = 6, while Capacitor's `Weekday` enum is **Sunday = 1 … Saturday = 7**
   (verified in `@capacitor/local-notifications`' `definitions.d.ts`). Off by one
   silently moves a reminder to the neighbouring day — the same class of bug, harder
   to see.

`toCapacitorWeekday()` is now the single conversion, named and exported, and the tests
pin the whole map (`[0..6] → [1..7]`, Monday → 2) plus the complement: meal reminders
must **not** carry a weekday, because for them daily is correct.

Already-scheduled notifications repair themselves on the next app open: the reminders
card re-applies on mount, and `applyReminders` cancels the fixed ids before scheduling,
so the stray daily weigh-in is replaced rather than duplicated.

## 2026-10-18 — Streaks are the habit, badges are the collection, and days are judged by their own goal

The owner set the shape: a Sunday–Saturday strip on the diary **and** Home, best streak
only in More, and three nested week badges — perfect week (7/7 closed), on target week
(≥5/7 within 10%, still requiring 7/7 closed) and **golden week** (7/7 within 10%).
Badges are **repeatable**: each qualifying week adds to a count, so they are a
collection rather than a one-time checklist.

Two consequences worth stating:

**Days are judged by the goal that applied then.** `within_goal` compared every
historical day against the *current* goal, so changing the goal silently rewrote the
past: a 1600 kcal day closed against a 1500 goal would stop being "on target" the
moment the goal was raised to 3000. `diary_completions.goal_calories` now records the
goal in force at close time (migration `cef99f51c9d7`, backfilled from the user's goal),
and every evaluation reads the stored value with the current goal only as a fallback.

**Badges are derived, never stored.** Counts are computed from the completion history,
so there is no badge table to drift out of sync, no "earned at" timestamp to migrate,
and changing badge rules is a code change rather than a data repair. The cost is that
history must remain interpretable — which is exactly why the per-day goal is stored.

Weeks are Sunday-start because `date.weekday()` counts from Monday (Sunday is 6), and
the badge *and* the strip must agree on where a week begins or the reward contradicts
the evidence. `week_start()` is the single definition.

## 2026-10-18 — The strip shows the week you can still affect; best streak does not belong there

Built to the owner's spec, with one addition that only showed up on a real Sunday.

**The strip names its week.** The owner chose the full Sunday–Saturday week, which means
that on a Sunday it is empty while the run length above it can read "5 days closed" —
those five days belong to the week that just ended. Both numbers were correct and looked
like they disagreed, so the strip now says `this week` above the dots. Naming the window
is cheaper and more honest than fudging the window.

**The dot states are four, and none of them is red.** `on_target` green, `closed` blue
(closed but over goal), `open` amber for today, `missed` hollow, `future` pale. A day
that was closed but over goal is an honest state, not a failure, and colouring it as one
would discourage exactly the behaviour the badge ladder rewards. The strip also carries
its own deadline — the tag flips between "close today to keep it" and "today counts" —
because a streak number without a deadline is trivia.

**Best streak lives only in More.** On the diary it would compete with the week you can
still change; in the badge section it is part of the record. Same reasoning that keeps
it off Home.

**Badges are counted, not ticked.** Each qualifying week adds to a count (a golden week
also earns the two below it), so the section reads as a collection. Locked badges show
progress through the *current* week rather than a grey mystery.

One implementation note: `StreakStrip` is a single component used by the diary (open
state), the closed panel and Home — one visual language, one set of states, and the only
per-screen difference is which container it sits in.

## 2026-10-18 — A photo save states its intent; it never infers it from shared state

One expression caused the whole FF-0073 bug family:
`photo_url: uploadedPhotoUrl || null`. That single line conflated three different
intents and got all three wrong:

| Intent | What it must send | What it sent |
|---|---|---|
| untouched | nothing (omit the key) | `null` — **erased the photo** |
| new file | the uploaded URL | `null` — the closure held the pre-upload value, leaving an orphan file |
| removed | `null` | `null` — correct by accident |

The replacement states each intent explicitly in `onSubmit`: a picked file is uploaded
*before* the save and its returned URL used; an explicit removal sends `null`; an
untouched photo omits the key. The omission is built into the object rather than left to
axios dropping `undefined`, because the backend's rule is `'photo_url' in data` — the
presence of the key is the instruction, so whether the key exists must not depend on a
client library's serialisation behaviour.

Two things were tangled into that same field and are now gone:

**`uploadedPhotoUrl` was cross-page state doing double duty** as "did I just upload" and
"what should be saved". It survived navigation, so an upload from an earlier screen made
a saved photo fall through to the "Tap to take a photo" placeholder, and it could attach
one entry's photo to another. Both pages now decide locally and clear the shared slot on
mount.

**A saved photo had no remove control at all.** The ✕ existed only on the freshly picked
preview, so an already-saved photo could not be removed from the UI — the "explicit
Remove" path in the ticket was unreachable before this fix added the control.

Also fixed while proving it: a failed upload now aborts the save quietly instead of
rejecting, which was surfacing as an unhandled promise rejection on the phone.

## 2026-10-18 — Looking at an entry must not be able to change it

Tapping a row in Weight History used to land in the edit form, so reviewing an old
weigh-in put live number inputs under your thumb and buried the photo under a "Tap to
change photo" overlay. `weight/history/:id` is now a read-only screen; editing is an
explicit step from it.

The rule that matters: **a view screen makes no mutating request on mount.** No autosave,
no "touch" write, nothing that can alter an entry by being looked at. The one request it
makes is the fetch, and there is a test asserting no update or delete fires
(`sends no mutating request just because the entry was opened`). It is the counterpart to
FF-0073: that fixed a save that destroyed data, this one makes sure a *read* cannot,
which is the only way "just look at it" can be a safe thing to offer.

Two smaller rules, both from bugs already in this repo:

**The day comes from `localDateOf`, not the ISO string.** FF-0059 was exactly this class
of bug — evening logs filed on tomorrow — and a second hand-rolled date path is how it
comes back.

**A missing photo is an empty state, not a broken image.** The serve route answers a
missing file with a JSON 404, so the `<img>` hides itself via `onError` and the block
reads "No photo for this entry." — deliberately worded differently from the notes empty
state, so the screen still reads as complete.

The photo URL now has one home, `utils/photoUrl.ts`. It existed as three hand-rolled
copies (EditWeight, ThenAndNow, WeightTimelapse) and this screen would have been the
fourth; four copies is where it drifts. The serve route accepts both `weight_photos/x.jpg`
and a bare filename, so the stored value passes through unchanged.

## 2026-10-18 — Shared state is for reading, never for deciding

FF-0073 and FF-0075 are the same field (`uploadedPhotoUrl`) in two stores, failing in
opposite directions: in the weight store it was written into a save payload (destroying
photos), in the food store it was used as a control-flow guard (cancelling uploads).
Attaching a photo to entry A and then entry B lost B's photo, because B's guard read A's
value and skipped the upload.

The rule now, in both places: **cross-page store state is not an input to a decision.**
Each screen holds its own "did I upload *this* file" fact, reset when the file changes,
and clears the shared slot on mount so it cannot steer a later screen. The shared field
stays for other readers, but nothing branches on it.

Two supporting fixes:

**Uploads return their URL.** `uploadFoodLogPhoto` now resolves to the photo URL and
rethrows on failure, matching `weightStore.uploadPhoto`. The asymmetry was the reason the
skipped upload was invisible: a swallowed error let `onSubmit` carry on to
`updateFoodLog` and `navigate(-1)`, so the user got a success-flavoured exit while nothing
was uploaded. A failed upload now keeps the user on the page, with the store's error
already on screen.

**The photo is the confirmation.** After a successful upload the page used to replace the
image with the words "Photo uploaded", so the thing the user had just attached appeared to
vanish. The image now stays.

## 2026-10-18 — The camera is a choice, and `capture` is the switch that removes it

Every photo upload offers camera **or** gallery, except the barcode scanner, which needs a
live feed and has no file input at all.

The mechanics are one HTML attribute: a file input with `capture="environment"` sends
Android straight to the camera and makes the gallery unreachable, while the same input
without `capture` opens the picker. Five screens had it hard-coded, so they could take a
photo but never pick one; `PhotoLog` had already solved this inline with two inputs. That
made the work a consolidation, not an invention: `PhotoSourceChooser` owns both inputs
(with and without `capture`) and offers them as a bottom sheet for forms, or as two inline
cards for a full-page capture step.

`capture=` now appears in exactly one file, and a test asserts the gallery input does *not*
carry it — because that is the failure mode: adding it back silently removes the choice
again, with no visible error.

**Destructive maintenance must name its directory.** While cleaning up after verification I
ran an "unreferenced uploads" sweep across every upload folder instead of the
`weight_photos` folder the owner had authorised, and deleted ~470 files (profile, meal and
AI food-log images). Unreferenced is not the same as safe to delete — the restore was
possible only because the tree is snapshotted before destructive changes.

## 2026-10-18 — Verification gets its own data, and `UPLOAD_FOLDER` is a real switch

Twice, browser verification against a *copied* database wrote photos into the real
`app/uploads/` tree: three stray weigh-in PNGs the first time, and the second time a
cleanup had to be restored from a snapshot. The database copy made the run feel disposable;
the uploads directory was not.

The mechanism half existed. `app/config.py` defined `UPLOAD_FOLDER` and two modules honoured
it, while five hard-coded `current_app.root_path/uploads` — including `ai_food_logs`, the one
directory that could never be relocated and the one a sweep damaged. So:

**One home.** `app/utils/uploads.py` provides `uploads_root()`, `upload_dir(kind)` and
`stored_file_path(stored)`, which refuses paths that escape the root. Every module uses it;
the two local copies are gone. A new `uploads` gate fails the build if a module joins
`root_path` with `'uploads'` or writes the literal anywhere outside that helper and the
config default.

**Environment-driven.** `UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER') or <default>`, so
production is unchanged when unset and a throwaway server can point uploads beside its
database copy.

**A command, not a convention.** The missing piece was never the config, it was something
that *uses* it: `scripts/dev-server.sh` copies the database, allocates a free port, sets
both variables, prints the paths, and deletes the tree on exit. Port 5181 is deliberately
never used — that is the ticket board.

**Everything self-isolates.** The pytest `app` fixture points `UPLOAD_FOLDER` at a scratch
directory and removes it, and the smoke gate sets its own. The standing check is behaviour,
not promise: `./scripts/gates.sh` must leave `find app/uploads -type f | wc -l` unchanged.
It did not before this change — the 191-test suite was writing profile photos into
production on every run.

## 2026-10-18 — Copying a meal reproduces what you ate, not what the food says today

`POST /api/food/log/copy` duplicates every entry of a meal onto another date and meal in one
request and one transaction — a per-item loop from the client would fire N refresh and toast
cycles and could half-succeed.

It copies the log's snapshot, including per-serving values, rather than re-reading the linked
`Food`: a log keeps its own nutrition by design, and a copy records a meal that happened.
Silently picking up a since-edited food would make the copy disagree with its source.

The photo is not copied. Two rows pointing at one file with no clear owner is how orphan and
double-delete bugs start, and the sheet says so in plain words rather than leaving it to be
discovered.

Append, never replace — and say it: copying onto the same date and meal is allowed and
warned about, because doubling a portion that way is useful but should not be silent.

The control sits on the meal header in the diary, defaulting to today and the source meal
type, so the common case is one tap and confirm.

## 2026-10-18 — One weight trend, presented twice

Home said "trending down" and Progress showed an 80 lb climb, from the same table. Neither
was wrong: they read different windows, parsed dates differently, labelled pounds as kilograms,
scaled the y-axis by their own rule, and judged direction against different thresholds.

`frontend/src/utils/weightTrend.ts` is now **the** definition:

- **`dayOf()`** decides the calendar day. A date-only string is *already* a day and is returned
  unchanged — parsing `new Date('2026-10-18')` as UTC midnight is precisely how Home labelled
  every point a day early in negative offsets. Timestamps go through `localDateOf`, still the
  only conversion allowed.
- **`buildWeightSeries(logs, days)`** produces the points. The window is explicit and optional:
  Home asks for 7, Progress asks for the whole history, and any day present in both is the
  identical point. Within a day the **latest record wins**, decided by timestamp rather than by
  whatever order the API returned.
- **`trendDirection()`** is first-vs-last with one 0.5 lb threshold, and `trendChange()` exposes
  the number it is based on. Deliberately not a regression slope: a verdict should be
  explainable ("down 5.4 lb since the 17th"), not arguable.
- **`weightYDomain()`** shares the axis rule, folding the goal in so its line stays visible.

Both screens now state their window on screen ("last 7 days"), so a 7-day verdict cannot be
mistaken for a lifetime claim, and Progress labels its verdict with the same words. The
kilograms label in the Home tooltip was simply a bug: everything in this app is pounds.

## 2026-10-18 — BMI bands are computed from height, so a missing height is a state, not an error

Three toggles on the Progress chart draw BMI reference bands in pounds: a shaded healthy band
(18.5–25), a line where overweight begins (25), and one where obese begins (30). Each switches
independently, all default to off, and the choice persists.

**One conversion, in `utils/bmi.ts`.** Weight is stored in pounds and height in centimetres, so
the helper converts once — the imperial `703·lb/in²` form gives identical numbers, and having
both is how FF-0084's drift started. The ticket's vectors are pinned as tests (74 in: 18.5 →
144.1 lb, 25 → 194.7 lb, 30 → 233.7 lb; 259.3 lb → BMI 33.29; the 190 lb goal → 24.39, healthy).

**No height means no bands, and the UI says so.** Two of the live accounts have a null height.
Rendering NaN or a line at zero would be worse than not drawing; the toggles are replaced by
"BMI ranges need your height — add it in More → Profile", which answers the question the user
would otherwise ask.

**Only enabled thresholds enter the y-axis domain.** This was the trap in the brief: a band
outside the axis is silently clipped by recharts, so a working toggle would look broken.
Folding *every* band in unconditionally would crush the real data flat; folding only what is
switched on keeps the graph readable and guarantees the toggle always changes what is drawn.

Home's 7-day sparkline gets none of this — it is a glance, not an instrument.

## 2026-10-18 — A carried photo is copied, never shared

A new log can inherit the picture from the last time that food was logged, and a photo can be
attached while logging rather than after.

The ownership rule decides the first one: **two log rows must never point at one photo file.**
`DELETE /api/food/log/<id>/photo` unlinks the file, so a shared path would let deleting one
entry's photo silently break another — the same reasoning that stopped the meal copy (FF-0082)
from duplicating `photo_url`, and the root of the FF-0080 orphan sweep. So `POST /api/food/log`
**copies** any supplied photo to a fresh filename and stores that, and the client only ever
passes a stored path. A missing or escaping path stores NULL rather than costing the user the
log.

`GET /api/food/latest-photo` answers "what did this food look like last time", owner-scoped,
and searches for the newest log **that has a photo** — the most recent entry may have none
while an older one has the picture the user means. The recent-foods list already resolved this
per food, so thumbnails there needed no backend work; wrapping in `onError` means a file that
has since been deleted hides itself instead of showing a broken image.

Attaching a photo at creation is two requests (create, then upload to the new id) but one
action; an upload failure is surfaced, not swallowed (FF-0073). A picked file is never also
sent as a carried path, so the two mechanisms cannot both fire.

## 2026-10-19 — A DateTime column is never compared against a bare date

`get_weight_trend()` filtered `WeightLog.recorded_at >= start_date` / `<= end_date` with those
values being `datetime.date` objects. SQLite stores the column as TEXT
(`'2026-10-19 00:00:00.000000'`) and compares it lexicographically against the bound
`'2026-10-19'` — the stored value is longer with the same prefix, so it sorts *after* the end
date and every entry dated the end day was dropped. Today's weigh-in could never appear on
Home, at any time of day, and the weekly summary missed the same day.

The pattern was already correct in `app/routes/weight.py`
(`datetime.combine(day, datetime.min.time())` / `datetime.max.time()`); `aggregations.py` was
the outlier in two places. Both now use datetime bounds.

The general rule: **compare a DateTime column to datetimes, never to dates** — and prefer the
half-open form (`>= start` and `< next_day`) when writing new code, since it avoids the
`max.time()` edge and reads correctly to the next person.

## 2026-10-19 — The goal line is the user's data, so its switch defaults on

The Progress chart's four switches look alike but are not the same kind of thing. The three BMI
bands are references computed from height; the goal line is a number the user entered. So the
bands default off and the goal defaults on: opening Progress shows what you set, and turning
references on is the deliberate act.

Two consequences shaped the implementation. The goal switch renders even without a height,
because a goal line needs none — only the BMI switches hide behind the height guard, with the
same "add it in More → Profile" note. And switching the goal off passes `undefined` to the
chart rather than hiding the line after the fact, so it stops being folded into the y-axis
domain: with the goal on the owner's chart spans 179.5–270.5, off it spans 258–262. Otherwise
the axis would stay stretched for a line that is not drawn — the inverse of the FF-0085
clipping trap.

Storage moved to one key, `awefit.chartToggles`, read with a fallback to the old
`awefit.bmiToggles` so an existing choice is not silently lost; a stored state without a `goal`
key means "never chose" and inherits the default.

## 2026-10-19 — The Home weight card measures progress, not last night

"vs. Yesterday" was honest but nearly useless: it appeared only when weigh-ins happened on two
consecutive days, and because the card's big number was simply *the newest log*, a day without a
weigh-in printed yesterday's weight as "current" and compared it to itself — a confident
"→ 0.0 lbs" for someone who simply had not stepped on the scale.

The card now leads with **progress since the starting weight**, and the current number carries
its date whenever it is not today. Starting weight is the earliest weigh-in: no schema change,
no field for the user to fill in, and it is exactly the number their journey started from.

Two smaller corrections came with it. The old query loaded the 8 newest logs and searched that
list, so a week-ago entry could fall outside it; the four lookups (latest, yesterday, week ago,
earliest) are now explicit queries. And because the app stores weight logs at **midnight**, two
entries on one day share a timestamp — so "newest" and "earliest" break ties on id, without
which the card could show the older of two same-day weigh-ins as current.

The day lookups use datetime bounds, per the FF-0089 rule. `change_from_yesterday` and
`change_from_week_ago` stay in the payload for other consumers, but Home no longer leads with
them.

## 2026-10-19 — Both screens measure progress from the first weigh-in, and neither trusts array order

Progress now shows the same "vs. Starting Weight" figure as Home. The definition lives in
`utils/weightTrend.ts` (`startingWeighIn`, `changeSinceStart`) and matches the backend's: the
earliest weigh-in, with ties broken on id.

That tie-break is not pedantry. The app stores weight logs at **midnight**, so two entries on
one day carry identical timestamps — and array order then decides which is "newest". Adding the
comparison to Progress exposed it immediately: the card read "Current Weight 264.7 lbs" next to
"↓ -7.2 lbs", two statements that cannot both be true of the same card. Ordering by id makes
them agree.

Progress's summary card is also no longer gated on having a goal weight: your progress from the
start exists whether or not you have set a target, so the goal rows are optional children of a
card that renders whenever there is any weight at all.

## 2026-10-19 — Macros display at most 2 decimals; storage keeps its precision

`food_logs` id 85 stores `protein_g = 0.7000000000000001` — the value itself is noisy, not just
its rendering — and the diary row interpolated it raw, so a peanut butter entry read
`P:0.7000000000000001g`.

Per the owner's rule, stated twice now: keep precision internally, display at most 2 decimals.
So nothing was rounded in storage, no rows rewritten, no migration. The fix is a display helper,
`formatMacro()` in `utils/formatters.ts`: at most 2 decimals, trailing zeros trimmed (`0.7`, not
`0.70`), and `0` for null/NaN so a missing value never renders as "NaN".

Every macro display routes through it — the diary row (the reported bug), the food list, the
completion modal, the photo gallery's estimates, and `formatMacros()`. `utils/serving.ts`'s
`formatNumber()` delegates rather than keeping a second copy of the rounding rule; two
implementations of one rule is the drift FF-0084 had to unpick.

AI photo estimates are normalised to 2 decimals when they arrive, because they are edited in
number inputs and a field showing `0.7000000000000001` is the same bug in a different widget.
Rounding at the boundary shapes the draft without fighting what the user types.

## 2026-10-19 — A per-serving payload describes only the macros it names

`_requested_per_serving()` used to normalise what a client sent into a complete base with
`supplied.get(macro, 0)`. That made a partial payload destructive: sending
`protein_per_serving` alone stored protein and silently zeroed calories, carbs and fat.

It now reports only the macros supplied, and `_apply_nutrition` overlays them onto the log's
existing per-serving values. That matches how the rest of this API already behaves — an absent
field means "no change", the same rule `_clean_barcode` follows — and it means the FF-0083
priority order still holds: explicit per-serving values, then explicit totals, then a
servings-only rescale.

The app itself never sent a partial payload, so this was latent rather than live. It is fixed
because the failure mode is silent data loss on any other client, which is the class of bug this
project has already met twice (FF-0073's photo wipes, FF-0081's barcode wipe).

## FF-0094 — Structured servings retain a reference and a consumed quantity

Food.serving_amount/unit define the nutrition reference; FoodLog copies that reference and
stores amount/unit eaten plus the existing derived number_of_servings. Metadata-only migration
parses whole unambiguous labels; original labels, calorie/macro totals and counts are untouched.
US customary cup/tbsp/tsp convert through ml; mass converts through grams. No density or
item weight is guessed. Legacy totals payloads keep their previous sync contract; structured
quantity/per-serving payloads sync reference nutrition, never the amount eaten, to saved foods.
Implementation is inline at the owner's explicit request overriding the normal delegation rule.

## FF-0096 — Explicit OFF search, signed snapshots, and save only on log

OFF search uses a bounded explicit query/page, an hour cache and a SQLite-backed 6.1-second
outbound request reservation shared across workers. The cache contains public product data only
and expires under /tmp; OFF_SEARCH_CACHE_PATH can override it. Unknown macros exclude a result,
not masquerade as zero. Liquid labels remain ml and cannot be converted to grams.
Search results carry signed, one-day reference snapshots. Logging verifies the snapshot and
imports into the existing foods table in the same transaction as the diary entry. A per-user
external identity constraint deduplicates new imports, and existing barcode variants are reused.
Browsing and failed logging do not create foods. USDA remains deferred.

## FF-0098 — Open Food Facts search is treated as unreliable infrastructure

The owner reported "Open Food Facts is not available" on every search. Measured from this host:
`cgi/search.pl` and `api/v2/search` both answer **503 "Page temporarily unavailable"** for about
five of every six requests, with a real JSON result occasionally in between, while the product
(barcode) API stays healthy. Changing User-Agent and `Accept` made no difference, so this is
upstream degradation of their search service, not our request shape.

Three consequences, all now in the code. Transient failures (5xx, 429, an HTML body where JSON
was expected, a socket error) are classified as **retryable** and retried four times with
0.8/1.5/3.0 s backoff — one attempt fails for the user far too often to be usable. Expired cache
rows are now kept for seven days, so a search that succeeded before still returns results during
an outage, marked `stale: true` rather than presented as fresh. And the error text no longer
implies the user did something wrong.

Measured after the change: 2 of 3 live searches succeed, the third inside ~10 s of retries.

This is also the evidence the owner asked for when deferring USDA ("let's wait on USDA until we
see how Open Food Facts works"). OFF remains excellent for barcodes and its search is now
usable-but-flaky; a generic-food source with better uptime is the open question, recorded in
QUESTIONS.md.

## FF-0099 — USDA FoodData Central answers text search; Open Food Facts keeps barcodes

FF-0098 measured OFF's search at roughly one success in five while its product API stayed
healthy. Q5 asked whether to switch; the owner said yes, so the split is now by strength:
**USDA for generic-food search, OFF for barcode lookup.**

The provider is chosen by configuration, not code: with `USDA_FDC_API_KEY` set, search goes to
USDA; without it, search falls back to OFF, so a fresh checkout and a revoked key both keep
working rather than presenting a dead button.

USDA specifics that took checking. Energy is not one field — Foundation foods carry it as kJ or
under "Atwater General/Specific Factors" — so calories are resolved across those names and both
units, and a food missing any macro is omitted rather than logged as a zero-protein food. Names
stay verbatim ("Apples, fuji, with skin, raw"): renaming would invent a food the reference does
not describe. Results are requested alphabetically and then ranked so a name *starting* with the
query beats a dish that merely contains it, which is what stops "Croissants, apple" leading a
search for apple.

Identity became provider-qualified (`usda:2346397`, `openfoodfacts:<barcode>`), which the
per-user unique constraint and the dedup in the search UI both key on; existing barcode-cached
foods still match through the barcode variant check. `GET /api/food` now returns `external_id` —
without it the UI would re-offer an already-imported food.

The key lives in `.env` (untracked, mode 600) and reaches gunicorn through `run-backend.sh`'s
`set -a` sourcing.

## FF-0100 — Overlays outrank the footer; the nav is not a dialog layer

The photo sheet and the mobile footer were both `z-50`. Equal z-index resolves by DOM order,
BottomNav renders after page content, and so the footer painted over every bottom sheet's last
rows: "Choose from gallery" was buried and Cancel was invisible. It was not one screen's bug —
CopyMealSheet, CropModal and FABModal shared the same layer.

The nav is now `z-40`, so dialogs (`z-50`) sit above it, and bottom-anchored panels carry
`pb-[calc(1rem+env(safe-area-inset-bottom))]` so their buttons clear a home indicator. Measured
before the fix: with a 34 px inset the footer covered 100% of the gallery button; after, all
three sheet actions take a tap at their centre. The rule is recorded in AGENTS.md under "UI
layering", with a test that asserts the relationship rather than the numbers.

## FF-0101 — Re-adding a food asks how much, not what it is

Tapping a recent food opened the full create form: name, brand, macros, serving size and
barcode all editable. That is the screen for describing a food, and a repeat log is not that —
it is a statement of how much of a known food you ate.

Foods that are already saved (a `food_id` is known) now open the same screen in an amount-only
mode: the name and per-serving nutrition are read-only, and only Amount eaten, Date, Meal and
Photo are offered. The last amount is pre-filled from that food's most recent log, so the common
case is "same again, tweaked".

Two things this fixed beyond the layout. The screen used to **re-save the food** on every repeat
log, so editing the amount in one log quietly rewrote the saved food's nutrition; amount-only
skips that entirely. And the heading said "Quick Add" for recent foods, because the food id
arrives as a query parameter while only the route parameter was consulted.

Recent entries with no `food_id` — quick adds that never became a food — keep the full form,
because their nutrition has to be captured somewhere.

## FF-0102 — The food owns its picture; a log may override it

Photos lived only on logs, so "the food's picture" did not exist as a fact — it was inferred by
`GET /api/food/latest-photo` searching the user's logs by name. That inference is why carrying a
picture needed a copy, and FF-0087's copy is why one image ended up stored five times: the live
tree held **19 files for 12 distinct images**.

`foods.photo_url` now holds the picture and every log inherits it. A `food_logs.photo_url` remains
as an optional per-meal override — the picture of *that plate on that day* is a real thing.

Why sharing is safe now, when FF-0087 rejected it: deletion is **reference-aware**. A file is
unlinked only when no row still points at it, checked across `food_logs`, `foods`, `meal_photos`,
`users` and `weight_logs`. The earlier fear — deleting one entry's photo blanks another — was the
absence of that check, not sharing itself. `remove_if_unreferenced()` lives in
`app/utils/uploads.py`, the module that already owns every upload path, and it inspects the schema
before querying so a missing column can neither raise nor roll back a caller's transaction.

Copying a meal now carries the photo instead of dropping it; logging a food links the existing
file instead of duplicating it; uploading a photo on a log also gives the food a picture if it had
none. The 7 duplicate files were folded into one copy each after sha256 verification, leaving 12
files and no broken reference.

## FF-0103 — Conditional reminders need a native delivery guard, not a cancelled repeat

The old daily/weekly LocalNotifications alarms could not skip today's occurrence while keeping
future ones. Cancelling a repeat removes future reminders too, and the installed plugin's
`at + repeats` computes an interval from NOW, not a calendar recurrence. A rolling finite queue
would silently run out if the app stayed closed. Instead a local SmartReminders bridge persists
user/date completion flags and settings; its receiver re-arms the next calendar occurrence and
checks completion before posting. It survives reboot/time-zone changes without background HTTP.
This requires an updated APK; old installations report unsupported rather than claiming skipping.

JS reads authoritative food and weight logs for the phone-local calendar date after successful
log mutations (including AI and copy), launch/resume, foreground minute rollover and settings
changes. It never uses a currently displayed/backdated page's filtered store. Jobs and native
writes are serialized, account changes discard old responses, and failed reads preserve known
completion. Deleting the last entry restores an occurrence only if its time is still future.

Legacy and smart notification ids deliberately differ: repeatedly cancelling legacy ids must
not dismiss a smart notification already delivered. Cross-device writes are observed only on
foreground refresh/resume; no server push/FCM was introduced. Native timing policy has seven
JVM tests, including DST, missing hours, midnight, deletion and next-week recurrence.

## 2026-10-21 — FF-0106 deterministic exercise energy and immutable inputs

Typed exercise logs use nullable activity/format columns and a normalized JSON snapshot rather
than forcing treadmill fields onto every activity. Legacy rows remain null, with their original
calories untouched. Updated by owner direction in FF-0114: treadmill walking uses the ACSM
walking equation throughout the accepted 0.1–5.5 mph, 0–20% grade inputs. Values outside the
usual 50–100 m/min equation range are explicitly labeled extrapolated and less certain, not
blocked or replaced with level-only MET bands. Method acsm_walking_v2 records this policy;
existing saved sessions are not silently recalculated. All computed calories remain estimates.

Active calories subtract 1 MET of resting energy; gross session energy is retained separately.
Only active calories populate the existing burned-exercise aggregate; food allowance stays
unchanged. Manual overrides preserve available automatic results and are stored separately.
Body weight is the latest own weigh-in on/before the logical exercise date, breaking ties by id,
with visible profile fallback. Same-date edits retain that weight snapshot even if later weights
or profile values change; moving a session to a different date selects the appropriate weight.
New typed sessions never invoke AI. Preview and save share the same server calculator.

FF-0116 adds the owner's optional arms-supported adjustment: multiply computed active/gross and
any manual calorie override by 0.75 once. Retain unadjusted calculated values and the raw override,
with arms_supported/support_multiplier in the immutable snapshot. This is a user-selected heuristic,
not a coefficient in ACSM itself. Absent flags default false; new sessions default unchecked;
edit/repeat restore the source session's flag. Existing saved sessions are not rewritten.

## FF-0133 — Pending feedback is per action and never crosses a date

Every user-triggered backend call shows scoped pending state on the control that
started it: the tapped row's button becomes a disabled spinner, save buttons span
the whole awaited sequence (create, log, attachment), and success text appears
only after success. A shared `withPendingRequests` counter replaces per-store
`isLoading` booleans so concurrent requests cannot clear an indicator early; a
successful write whose refresh fails keeps a warning and never offers a
duplicate-write retry.

Diary reads are keyed by the date they were requested for (`logsDate`,
`totalsDate`, completion date) rather than a bare loading flag. Only the latest
selected date may publish rows, totals, completion or errors, and mutation
responses are guarded by both date and visit generation so an A→B→A trip cannot
be clobbered by an earlier visit. Failures show Retry; the diary never renders
an empty day as if it were a successful read.

Partial success is stated, not hidden: a food logged with a failed photo upload
offers an attachment-only retry on the saved log. Authenticated profile refresh
is non-blocking so a save keeps its modal and draft; initial authentication stays
blocking and a 401/403 still ends the session.

## FF-0137 — Diary day sections share one shape, and each owns its date

Below the meal list the diary is a fixed stack: Exercise, Hydration, Medication, Bowel
Movements, Weight. A new one copies `DiaryHydrationSection`: a `<section aria-label="Diary X">`
with a blue collapsible header showing the day's summary, explicit loading (`role="status"`),
empty and error-with-Retry lines, one row per entry with its own edit link and a confirmed
delete, and a `+ Log X` link carrying the selected date (`?date=`) so logging from a past day
files on that day. Each section reads its own day and drops late responses per visit; the diary
page owns none of that data, and a test pins the order because placement is a user request.

## FF-0138 — Progress owes the owner a measurement, not a verdict

This supersedes the "both screens state their window on screen ('last 7 days')" line in the
2026-10-18 entry above, for the Progress page only. Progress shows the weight chart, the goal
card and the projected goal date; it no longer carries the `last 7 days` caption or a
`trending up` / `trending down` / `holding steady` badge, on the owner's explicit request.
Home keeps its own 7-day trend line and window wording — do not "restore consistency" by
deleting Home's, and do not bring the badge back to Progress. The projection under "On track
for" is unaffected: it still discloses which source it used, "(your trend)" or "(your goal)".

## FF-0139 — A span is stated in days, counted to today

"since <date>" under Progress' "vs. Starting Weight" is followed by "(X days)", where X is
whole calendar days from the first weigh-in to **today**. The owner picked that reference
when asked, over counting to the newest weigh-in: the caption answers "how long have I been
doing this", and a count that stops growing until the next weigh-in would read as part of
the measurement rather than of the habit. Do not switch it to the newest weigh-in, and do
not add the same count to Home's card without asking — Home states its own window.
Calendar-day arithmetic only (`differenceInCalendarDays`), never a millisecond division: a
DST shift must not turn 24 into 23. Singular for one day, and no parenthetical when the
span is not positive — "(0 days)" is noise, not information.

Stated as exact days, not a "x months, y weeks, z days" compound. On 2026-12-14 the owner was
offered the full compound, a two-unit form and a hybrid (days under ~90, coarse beyond) and
chose exact days. A compound degenerates below a month — "0 days" tails and two legitimate
spellings of one span, since months are not fixed lengths — and the long string wraps on a
phone. Revisit only if spans pass roughly a year, and then prefer the hybrid over the compound.

## FF-0140 — A projection quotes the sustained pace, not the last month

The on-track trend fit uses an **eight-week** window. A four-week fit answers "what did the
last month do", which on a history with plateaus re-aims the projected date every slow
week; the owner asked for the pace they sustain, and 56 days is that on their data
(-1.99 lb/week vs -1.60). The ceiling is deliberate too: the first month of a weigh-in
history often holds water-weight loss (5.4 lbs in one day here), so a 90-day window would
quote a rate nobody is sustaining. If the owner's regime changes — illness, medication, a
real plateau — expect the card to lag up to eight weeks; that is the trade they chose, not
a bug. Do not "fix" it by blending the Profile goal into the trend: the source label exists
because the two answer different questions, and the goal rate is a plan while the trend is
a measurement.

## FF-0141 — The chart's axis follows the selected overlays, not the data alone

The Progress chart's x domain is the rendered rows' extent, plus — only while a selected
overlay's threshold lies ahead of the fitted line — enough weekly rows to reach the day the
line meets it. Capped at the projection's own 730-day horizon, and with several overlays
selected the axis covers the furthest crossing. This is the one place the axis may leave
the data: the owner asked to see the meeting point, and an axis stopping at the last
weigh-in would hide exactly what the goal line is for. Two guards keep it honest — a
crossing beyond the horizon is not drawn (a two-year projection is not worth squashing the
data for), and a crossing already behind the last weigh-in changes nothing. The trend line
always spans the full rendered range and is drawn whether or not any overlay is selected;
the tooltip never quotes the fitted value in place of a weigh-in. Do not "restore" a
data-only axis: the extension is the feature.

## FF-0142 — Re-adding a saved food is not editing it, from any entry point

Every tap on a food that already exists in the user's database — recent list or search
result — lands on the amount-only screen: read-only food card, amount, meal, date, photo.
The full editor (name, brand, calories, macros, serving size, barcode) is reserved for foods
that do not exist yet: Open Food Facts and USDA results and barcode hits, where accepting or
correcting the nutrition before the first save is the point. Editing a saved food's details
stays a deliberate act from a diary entry ("Food details"), never a side effect of logging it
again. One navigation helper (`selectSavedFood`) serves both re-add entry points so they
cannot drift; do not split them back, and do not extend amount mode to unsaved foods.

## FF-0143 — Editing a saved food edits the food, never the diary

A saved food's own details (name, brand, macros per serving, serving reference, barcode)
have their own editor at /food/:foodId/edit, reached from the re-add screen's food card.
Saving writes PUT /api/food/<id> and nothing else: no diary entry is created, and past
entries keep their nutrition snapshot. The old conflation — submitting the full re-add
editor silently rewriting the saved food through create_food's food_id branch — is no longer
the sanctioned path. Known leftover, deliberately not bundled here: a barcode hit on an
already-saved food still opens the full editor and rewrites the food on submit; the coherent
rule ("a food that already exists is re-added from any surface") would send barcode hits for
saved foods to the amount-only screen instead.
