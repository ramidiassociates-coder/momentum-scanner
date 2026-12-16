# Aasha Signals on Instagram

Goal: help new learners understand what is happening in the Indian stock market, every day, in plain words.
The page **never** gives buy/sell calls, stock tips, price targets or "where the market goes next".

## 1. Page name ideas

Check availability in the Instagram app while signing up (the handle is the `@name`; the display name can be anything).

| Handle | Display name | Why |
|---|---|---|
| `@aasha.signals` | Aasha Signals · Market Made Simple | Same name as the app, easiest to remember (first choice) |
| `@aashasignals.learn` | Aasha Signals Learn | Backup if the first is taken; says "learning" |
| `@aasha.markets` | Aasha Markets | Short, wider than signals |
| `@marketmadesimple.in` | Market Made Simple | Pure education brand |
| `@nifty.explained` | Nifty Explained | Says exactly what the page does |

If you pick a handle other than `@aasha.signals`, add it in GitHub under *Settings > Secrets and variables >
Actions > Variables* as `INSTAGRAM_HANDLE` (for example `@aasha.markets`) so the images show the right name.

## 2. Bio (paste as is, 150 characters max)

```
📊 Indian stock market, made simple
📰 Daily recap · news explained · 1 lesson a day
🎓 Education only. No tips, no buy/sell calls
👇 Free app
```

Link in bio: the app link, `https://momentum-scanner-tu2ekmv2kyk7hrtbzns6pm.streamlit.app/`

Category: **Education** (set under *Edit profile > Category*). Do not pick "Financial advisor".

## 3. Profile picture

`assets/instagram/profile.png` (1080 × 1080, gold background with the app icon; it looks right inside
Instagram's circle).

## 4. Create the account (5 minutes, on your phone)

1. Install **Instagram** from the Play Store / App Store and open it.
2. Tap **Create new account**, enter a **fresh e-mail** for the page (better than your personal number), and type the code Instagram sends.
3. Choose the handle from the table above, set a strong password, add your birthday.
4. Upload `profile.png` as the photo, paste the bio, add the app link.
5. **Settings > Account type and tools > Switch to professional account > Creator** (or Business), category **Education**. This gives you free reach numbers (Insights) and allows scheduled posts.
6. Turn on **two-factor authentication** (Settings > Accounts Centre > Password and security).

Never share the password or login code with anyone, including in chat.

## 5. Daily routine (2 minutes)

The GitHub Action **Instagram post** builds the post for you:

| When (IST) | What | Slides |
|---|---|---|
| Mon–Fri evening, when the daily scan finishes (usually 6–7 PM) | **Market in 60 seconds** recap | Nifty / Bank Nifty / Midcap / VIX · how many stocks rose or fell · sectors · company news explained · lesson + quiz · results calendar · follow |
| Sat and Sun, 9 AM | **Weekend lesson** from the app's Learn corner | Cover · 2–4 lesson slides · quiz · follow |

To post:

1. Open the e-mail "Instagram post ready" (sent to `INSTAGRAM_TO`) on your phone and save the images in order.
   (No e-mail set up? Actions tab > *Instagram post* > latest run > download **instagram-post**.)
2. Instagram > **+** > Post > select the images in order (slide_1 first) > Next.
3. Paste the caption from the e-mail. Post. Best time: 6–8 PM on weekdays, 9–11 AM on weekends.

### Turn on the e-mail

Add one GitHub secret: `INSTAGRAM_TO` = the e-mail where you want the post. It reuses the `SMTP_USER` /
`SMTP_PASS` secrets you already set up for the subscriber e-mails.

## 6. Post templates beyond the daily recap

Make these by hand once a week or when something big happens. Keep the same style: one idea per slide, short
sentences, a "what it means" box, the disclaimer.

| Template | Example topic |
|---|---|
| **Big news explained** | "RBI cut the repo rate. What it means for your EMI, FD and bank shares" |
| **Results season explainer** | "Results week: what are revenue, profit and margins?" |
| **Jargon buster** (Reel, 20 s) | "What is a 52-week high?", "What is India VIX?" |
| **Myth vs fact** | "A low share price means a cheap stock: myth" |
| **IPO explained** | "How to apply in an IPO through UPI, and what GMP really is" |
| **App how-to** (Reel, screen recording) | "Read the Market tab in 30 seconds", "Try paper trading without real money" |
| **Weekly wrap** (Sunday) | Nifty this week, best/worst sector, one lesson learnt |

## 7. Rules for every post (SEBI finfluencer rules)

- **Never** say buy, sell, accumulate, target, stop-loss level for a named stock, "multibagger", or "this will go up".
- **Never** name a stock as an idea. Company names only appear as **facts** (results dates, news), never as a call.
- **No live or recent prices of individual stocks** with any view on them. Index levels and market breadth as daily news are fine.
- **No predictions** about where the Nifty or any stock goes next.
- Every image says "For learning only. Not investment advice"; every caption ends with the full disclaimer.
- No paid promotions of brokers, apps or courses unless the partner is SEBI-registered and you label it #ad.
- Reply to "which stock should I buy?" comments with: "We don't give stock tips. Here's how to research it yourself: …".

The generator (`instagram.py`) follows these rules automatically. If you edit the text, keep to them.

## 8. Automatic posting of Anna's Class videos (Reels)

Once this is set up, the **Instagram reels** GitHub Action posts the approved video due that day, every evening
at **7:00 PM IST**, using Instagram's official API. You never share your password with anyone.

Schedule (from the series bible): Mon–Fri daily lesson, Saturday Weekend Market Masala, Sunday funny video.
Only videos marked `"approved": true` in `social/reels.json` are posted. A posted video is logged, with its link,
in `social/posted.json`.

### One-time setup (about 20 minutes, best done on a computer)

| Step | Where | Time |
|---|---|---|
| 1. Make the page a **professional** account: *Settings > Account type and tools > Switch to professional account > Creator* (or Business). No Facebook Page is needed. | Instagram app | 2 min |
| 2. Go to **developers.facebook.com**, log in with Facebook (make an account if you have none) and tap **Get started** to register as a developer. | Browser | 5 min |
| 3. **My Apps > Create app**. Name: `Aasha Signals Poster`. Use case: **Manage messaging & content on Instagram**. Connect the business portfolio Meta offers (it can stay unverified). | Meta for Developers | 3 min |
| 4. In the app: **Instagram > API setup with Unified login > Create new configuration**. Token: **System-user access token** (never expires). Assets: tick your **Instagram account**. Permissions: keep **instagram_basic** and **instagram_content_publish**. Save. | Meta app dashboard | 4 min |
| 5. Generate the token for that configuration and copy it (it starts with `EAA`). Also note the **Instagram account ID** shown next to the account (a long number). | Meta app dashboard | 2 min |
| 6. GitHub repository > **Settings > Secrets and variables > Actions > New repository secret**. Add `IG_ACCESS_TOKEN` = the token, and `IG_USER_ID` = the Instagram account ID. | GitHub | 2 min |
| 7. **Actions > Instagram reels > Run workflow**, mode **check**. The log shows "connected to @yourpage". | GitHub | 1 min |

The system-user token never expires, so nothing needs renewing. (If you instead use *API setup with Instagram
login*, its token starts with `IG` and lasts 60 days; then also add a `GH_SECRETS_TOKEN`, a fine-grained GitHub
token with **Secrets: Read and write** on this repository, so it renews itself. `IG_USER_ID` isn't needed there.)

Keep the token secret: paste it only into GitHub's secret box, never into a chat or e-mail.

### Approving a video

Each new episode is added to the app (`videos/anna/`) and to `social/reels.json` with a caption and
`"approved": false`. After you watch and approve one, it is switched to `true` (Claude does this when you say
"approve", or edit the file on GitHub). To stop a post, set it back to `false` before the posting time (Mon 8 PM, Tue 7 PM, Wed 7:30 PM, Thu 8 PM, Fri 8:30 PM, Sat 12 noon, Sun 6 PM IST).

To post right now instead of waiting: **Actions > Instagram reels > Run workflow**, mode **publish**
(or **publish-short** for today's short Hindi/Telugu Reel).

### Collaborator posts (show every Reel on your personal profile too)

Every Reel invites **@ramidisanthosh_ca** as a collaborator (set in the workflow). To change it, add a repository
**variable** (not a secret) named `IG_COLLABORATORS` with up to 3 handles, comma-separated. Accept it in the
Instagram app (*notification > Review > Accept*); after that the Reel appears on both profiles and both sets of
followers see it, with likes and comments shared. The personal account must be **public**. If Instagram refuses
the invite, the Reel still posts without it.

### WhatsApp status with each Reel

WhatsApp has no way for any app to post a status automatically. The teaser is sent only after the Reel is live
(Reels post at the day's best time for reach in India: Mon 8 PM, Tue 7 PM, Wed 7:30 PM, Thu 8 PM, Fri 8:30 PM,
Sat 12 noon, Sun 6 PM IST), so a status never points to a Reel that isn't up yet. Right after each Reel posts, the workflow opens a
GitHub issue titled "📱 WhatsApp status ready" (GitHub notifies you by e-mail and in the GitHub app) with the
teaser download link and a caption that already contains the Reel link. On your phone: download the teaser, copy
the caption, then WhatsApp > Updates > + (Status) > pick the video > paste > send. Each queue entry can carry
`teaser` (repository path of the teaser video) and `wa_caption` (the status text, without a link).

### Reel covers

Every Reel gets a cover picture automatically (`reel_cover.py`): a frame with the kids and Anna, the Aasha Signals
logo, a gold "EPISODE 3" badge and the episode title in big letters, so people know what they will learn before
they tap. Covers are saved in `social/covers/`. To use your own picture, add `"cover": "path/to/image.jpg"` to the
entry; `cover_kicker` / `cover_title` change the text.


## 9. Getting more views (what Instagram rewards in 2026)

A new page's Reel is first shown to a small group of people who don't follow it. If they **watch to the end,
send it to a friend, save it or comment**, Instagram shows it to more people. Sends (shares in DMs) count the
most. A public profile alone doesn't bring views; the first 3 seconds and the share rate do.

What the automation now does:

| Change | Why |
|---|---|
| **Evening episode in Hindi** from 16 Dec (Episodes 1-5 again, from the start, then new ones). English episodes stay in the app | Hindi reaches the most people in India; a new page grows faster in one main language |
| **Second Reel every day at 1 PM IST** (Saturday 6 PM): a Telugu cut of an episode, under 1 minute (`videos/anna/shorts/`, `"slot": "short"` in `social/reels.json`) | Short Reels are watched to the end far more often than 2-3 minute ones, and Hindi and Telugu reach people the English episodes never reach. Lunchtime is the second scrolling peak in India after the evening |
| The short opens on a question card ("Share kya hota hai?") and ends with "full episode in Hindi/Telugu in the free app, link in bio" plus a Follow banner | Hook in the first second; sends people to the app (the goal), not to an English episode |
| Captions start with the question people search for ("Nifty 50 kya hai? Simple Hindi mein"), then ask for a **send** ("send this to a friend who...") and a **comment** ("what is your next question?") | Instagram search reads captions; sends and comments push reach |
| At most 5 hashtags, including a language tag (#ShareMarketHindi, #StockMarketTelugu) | Instagram allows only 5 hashtags per post since Dec 2025 |

To add shorts for a new episode: cut the WhatsApp teaser before its last 5 s "tap the link below" card, add the
Instagram end card (`anna-video/kids/source_v2/ig_short.sh` and `ig_card.py` in the project files), save as
`videos/anna/shorts/<ep>_<lang>.mp4` and add an entry with `"slot": "short"`.

What only you can do (5-10 minutes a day, in the Instagram app):

1. **Reply to every comment in the first hour** after a Reel goes up (1 PM and evening). Replies count as
   comments and keep the Reel in front of new people.
2. **Share each new Reel to your Story** (paper plane > Add to story) from both profiles, with a poll or question
   sticker ("Did you know what Nifty is? Yes / No").
3. **Send each Reel to 5-10 WhatsApp groups** (family, clients, school groups) with the Instagram link. Early sends
   in the first 30 minutes matter most.
4. **Accept the collaborator invite** on @ramidisanthosh_ca every time (notification > Review > Accept); otherwise
   the Reel does not show to that profile's followers.
5. **Pin the 3 best Reels** to the top of the profile (Reel > ... > Pin to your profile), so visitors follow.
6. **Comment on 5 bigger Indian finance / education pages each day** from the page (useful comments, no links).
   Their viewers tap through to your profile.
7. Once a week, check **Insights > Reels**: which Reel had the most *shares* and *watch time*. Make more like it.
8. After **1,000 followers**, turn on *Trial reels* for new ideas: Instagram tests them on non-followers first.
