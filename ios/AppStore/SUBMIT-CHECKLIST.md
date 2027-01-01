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
4. ~~Upload the build~~ Done. Build 1 went up 18 December, 20:31. **Build 2, with the introduction, went up 19 December, 00:54.** **Build 3, with the bigger N icon, went up 24 December, 20:11.** Apple processes it for 10–30 minutes and emails when it is ready or if something is wrong.
5. ~~Fill in the page~~ Done 24 December: texts, 6 images in two sizes, category, 13+, free, 174 countries (not mainland China), build 3 chosen.
6. ~~Owner answers~~ Done 24 December: reviewer contact, content rights (yes, with rights), not a trader (EU Digital Services Act; look at this again before adding tips), privacy answers published.
7. ~~Submit~~ **Submitted 24 December 2026, version 1.0 (build 3): "Waiting for Review".** It goes live by itself once Apple approves it.
8. **25 December:** Apple asked for more information (guideline 2.1, no fault found): a recording from a real iPhone and written answers. Sent the same morning (text in the review notes) and the same build resubmitted: "Waiting for Review".
9. **26 December:** version 1.0 went live.
10. **30 December:** version 1.1 (build 4) uploaded and submitted: "Waiting for Review". Tonight, new map, suggestions in Saved, Share the app. Releases by itself on approval.
11. **31 December:** 1.1 and 1.2 pulled, version 1.3 (build 6) submitted in their place. It was approved and on the App Store by 1 January 2027.
12. **1 January 2027:** version 1.4 (build 7) uploaded and submitted, 12:48: "Waiting for Review". Weekend page, swiping, map card, only Today, new icon. Releases by itself on approval. The store pictures are still the old ones (arrows after titles, plain N on the Friday note).
13. **1 January 2027, 13:28:** 1.4 (build 7) pulled and 1.4 (build 8) submitted in its place: "Waiting for Review". Adds the fix for saved plays with set dates on the weekend page, and the seven new store pictures in both sizes.

Review usually takes one to three days. Apple may ask a question by message in App Store Connect; answer there.

## Optional: TestFlight first

After step 4, add testers under TestFlight. Friends can try it on their phones before it's public. Worth doing a few days before step 7.
