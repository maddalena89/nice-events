# Submitting What's On: Nice & Nearby to the App Store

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
- Store images: six, in `screenshots/`, made 18 December
- First opening: pick your town, try the heart, choose the Friday note. Replay it from More
- Store text, keywords, review notes, privacy answers: `store-listing.md`
- Privacy page: to-do box removed, app section added, pushed to the site

## Before submitting (no account needed)

1. **Check the privacy page is live**: https://whatsonnice.com/privacy.html should have a section called "The iPhone app". Pushed 18 December; it goes live with the next nightly update. The contact address is hello@whatsonnice.com (privacy@ never existed), Supabase region confirmed EU.
2. **Send one real test event from the app**, then reject it in Supabase. Proves the form works end to end.

## Uploading (about 20 minutes)

1. ~~Check the app in the simulator~~ Done 18 December.
2. ~~Make the signed release build~~ Done 18 December: version 1.0, build 1, in `build/export/` on this Mac.
3. ~~Create the app page in App Store Connect~~ Done 18 December: "What's On: Nice & Nearby". Apple's automatic check of the build passed.
4. ~~Upload the build~~ Done. Build 1 went up 18 December, 20:31. **Build 2, with the introduction, went up 19 December, 00:54.** Apple processes it for 10–30 minutes and emails when it is ready or if something is wrong.
5. **Fill in the page** by pasting from `store-listing.md`, and drag in the 6 images.
6. **App Privacy:** answer as in `store-listing.md`.
7. **Choose build 2 (it has the introduction; build 1 doesn't), press "Add for Review", then "Submit".** ← the last step

Review usually takes one to three days. Apple may ask a question by message in App Store Connect; answer there.

## Optional: TestFlight first

After step 4, add testers under TestFlight. Friends can try it on their phones before it's public. Worth doing a few days before step 7.
