# Submitting What's on in Nice to the App Store

Updated 18 December 2026. The new developer account is active and set in the project.

## Done

- App is iPhone-only, portrait, version 1.0, bundle ID `com.whatsonnice.app`
- Encryption answer is in the app (standard HTTPS only), so Apple won't ask on every upload
- Opens on the paper colour, not a black screen
- Date chips fit the screen
- Tapping a reminder opens its event, also when the app was closed (confirmed 18 December with a real tap, app closed)
- Xcode licence accepted, signed in to Xcode with the new developer account, team set in the project
- Apple's privacy manifest is in the app (uploads are refused without it)
- Dates always follow Nice time, also on phones outside France
- Calendar checked in Apple's own Calendar app: right time, one alert 2 hours before; an exhibition adds only its last day; unsaving removes it
- Screenshots: `screenshots/`, retaken 18 December (weekend concerts, event page, map, More, add form)
- Store text, keywords, review notes, privacy answers: `store-listing.md`
- Privacy page: to-do box removed, app section added, pushed to the site

## Before submitting (no account needed)

1. **Check the privacy page is live**: https://whatsonnice.com/privacy.html should have a section called "The iPhone app". Pushed 18 December; it goes live with the next nightly update. The contact address is hello@whatsonnice.com (privacy@ never existed), Supabase region confirmed EU.
2. **Send one real test event from the app**, then reject it in Supabase. Proves the form works end to end.

## Uploading (about 20 minutes)

1. **Check the app in the simulator**, every screen.
2. **Make the signed release build.** This registers `com.whatsonnice.app` on your account and creates your signing certificates, so it needs your go-ahead.
3. **App Store Connect** (appstoreconnect.apple.com) **→ Apps → + → New App:**
   - Platform iOS, name "What's on in Nice", language English (UK), bundle ID `com.whatsonnice.app`, SKU `whatsonnice-ios-1`.
   - If the name is taken, try "What's on in Nice – Events".
4. **I upload the build** from Xcode. It takes Apple 10–30 minutes to process it.
5. **Fill in the page** by pasting from `store-listing.md`, and drag in the 5 screenshots.
6. **App Privacy:** answer as in `store-listing.md`.
7. **Choose the build, press "Add for Review", then "Submit".** ← the last step

Review usually takes one to three days. Apple may ask a question by message in App Store Connect; answer there.

## Optional: TestFlight first

After step 4, add testers under TestFlight. Friends can try it on their phones before it's public. Worth doing a few days before step 7.
