# Stage 8: Your Gap

Compare the target with the user's own company, stage by stage, so the plays address what the user is actually missing.

- **Compare like with like.** Put the target's third-party estimate next to the **same vendor's** estimate of the user's domain. Never compare a vendor estimate with the user's GA4 numbers.
- **Then use the user's real data for depth.** Search Console: which of the target's winning page families the user has, and their impressions. Analytics: the user's channel mix and signup conversion. Ad accounts: which networks the user runs.
- **Fill a gap table:**

| Funnel stage | Target (evidence) | User | Gap |
|---|---|---|---|
| Acquisition: search | 480 `/templates/*` pages, ~41% of non-brand traffic (Observed) | 12 template pages, 900 impressions/mo (GSC) | Page family missing |
| Referral | "Made with" badge on free outputs since 2024-12 (Observed) | No badge | Loop missing |

If the user has no data connected, run the same third-party checks on their domain and mark the comparison as estimate vs estimate. `teardown.mjs compare target.com --you yours.com` plus one more competitor gives a quick signal-by-signal list of what the target has that the user doesn't.

### Where They're Weak

Then turn it around: where is the target losing? Mine 1-2 star reviews (`reviews`), "switched from" and alternative posts, price rises, search families they dropped, markets they left, and slow support from stage 3. Group the complaints into themes with counts and dates, and check which line up with a dated move. Each theme the user can solve becomes a play: an alternative page, a switching offer, a positioning angle, a battle card. Method, sources, and the rules for comparative claims are in [references/weak-spots.md](references/weak-spots.md).
