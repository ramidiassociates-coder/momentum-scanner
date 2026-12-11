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
