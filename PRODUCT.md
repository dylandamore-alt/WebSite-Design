# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
One person: Dylan, the founder and CEO of WebTheory, a one-person AI web-design agency starting out around Woburn, Massachusetts. He is new to coding and GitHub, uses a MacBook, and runs everything from this dashboard. He wants it light, modern and easy to use, with plain words instead of jargon.

Second audience (customer websites only): owners of small independent local businesses (dentists, markets, tailors, restaurants, contractors, salons) who get a free demo of a new website by email and decide whether to buy it.

## Product Purpose
The WebTheory Command Center is a local Mac app (http://localhost:8420) where a team of AI agents finds local businesses that need a website, researches them, builds a tailored demo website for each, and drafts outreach emails for Dylan's approval. Success is paying customers: a setup fee plus a monthly plan, collected through Stripe.

## Positioning
The agents do the finding, researching, designing and writing; Dylan only approves. Each demo is built from that one business's real details before the owner has ever been contacted, so the pitch is "here is your new website", not "want a website?".

## Operating Context
- Runs only on Dylan's Mac (Python 3.11 stdlib server, SQLite, vanilla JS). Opened from a Desktop shortcut that pulls the latest version.
- AI work runs through Claude Code on the Mac with Dylan's Claude Pro sign-in, so every agent action spends his Pro limits. No paid API keys.
- Free, keyless data only: OpenStreetMap, Nominatim, Overpass, the businesses' own websites. Stripe is the only key, entered in Settings.
- Emails are never sent automatically. Dylan opens each draft in Gmail and sends it himself.
- Tabs: Overview, Leads, Websites, Map, Sales, Agents (a 3D "neural workspace" of agents), Finances.

## Capabilities and Constraints
- Lead kinds: no website, Facebook only, outdated site. Leads with an email are the ones that matter, because email is the only outreach channel.
- Customer demos are served at /preview/<id> on the Mac. They are not public yet.
- Prices are set in Settings (default $499 setup + $49/month).
- Must work offline-ish and start instantly: no build step, no npm, no frameworks.

## Brand Commitments
- Agency name: WebTheory ("for now").
- Dashboard: light colors, modern, easy to use. The Agents tab is the one place for a futuristic look: animated neural "strings of memory", like a brain.

## Evidence on Hand
- Real leads, emails, demos and drafts live only in Dylan's local database. There are no testimonials, case studies, customer logos or reviews for WebTheory yet: never invent them.
- Customer demos may only show facts, prices and reviews found on the business's own pages. Never fabricate reviews, ratings, awards or years in business.

## Product Principles
1. Dylan approves, agents do the work. Every outward action waits for his OK.
2. Plain words for a beginner. Every screen says what will happen in everyday language.
3. Spend Pro usage only where it earns money.
4. Truth over polish: no made-up data on the dashboard or on customer sites.
5. Every customer demo should look made for that one business, never like a template.

## Accessibility & Inclusion
WCAG AA contrast for text. Customer sites must work well on phones, since most visitors look a local business up on their phone.
