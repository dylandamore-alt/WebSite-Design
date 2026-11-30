# WebTheory Command Center

A local dashboard for running an AI web-design agency. It runs on your Mac, keeps everything in one small database file, and uses no paid services.

![Agents workspace](docs/screenshots/agents.jpg)

## Start it (one command)

1. Open **Terminal** and go to this folder, for example: `cd ~/website-design`
2. Run:

   ```
   python3 app.py
   ```

3. Your browser opens at **http://localhost:8420**. Leave Terminal open while you use it. Press `Control + C` in Terminal to stop.

You can also double-click **`start.command`** in Finder. (The first time, macOS may ask you to allow it: right-click it, choose **Open**, then **Open** again.)

> If your Mac says `python3` isn't installed, it will offer to install the "Command Line Developer Tools". Click **Install**, wait a few minutes, then run the command again. Nothing else needs installing.

## What's inside

| Tab | What it does |
| --- | --- |
| **Overview** | Leads discovered, qualified businesses, websites built and monthly revenue. A live mini map of your agents, the sales pipeline and a live feed. |
| **Leads** | Your built-in CRM. Search and filter every business, click one to see details, change its stage, add notes, or create a demo website for it. |
| **Websites** | Demo websites for leads, previewed right on your Mac. Run a QA check and mark a site "Ready to show" or "Live". |
| **Map** | Every lead on a real map, colored by stage. The circle shows your search area; the list on the right shows who's in range, nearest first. Everything is clickable: a dot shows the business with its phone, directions, stage and an Open button; an empty spot lets you find businesses there or add a lead; the legend hides or shows stages; drag the center pin to move your area. **🔎 Find leads in this area** sends the Lead Finder out. |
| **Sales** | Drag businesses through Discovered → Qualified → Demo created → Contacted → Converted. Outreach emails wait here for your approval. Approving opens the email **as a draft in your own mail app**; nothing is ever sent for you. |
| **Agents** | A 3D neural "brain": the Master Agent floats in the middle and your 8 specialist agents orbit around it, linked by glowing "strings of memory". When work moves from one agent to another, a pulse of light travels along the string. Drag to spin it, scroll to zoom, and click an agent to select it. **Open agent ›** goes inside that agent, where you can chat with it and edit its instructions, tasks, settings and history. |
| **Finances** | Revenue, expenses, profit and recurring income, a 6-month chart, and a place to add income or expenses. |

The **Live** button in the top right turns the agent activity simulation on or off.

### Finding real leads

Tell the **Master Agent** (or the Lead Finder) something like *"find leads"*, *"find plumbers in Boulder, CO within 15 miles"* or *"find more"*. The Lead Finder searches OpenStreetMap (free, no account) for local businesses in your area that need a website: ones with **no website**, ones with **only a Facebook or Instagram page**, and ones whose website is **out of date** (broken, not secure, not mobile-friendly, years old, parked or "coming soon"). It opens those websites itself, for free, and saves any email written on them or their contact page. It skips chains and businesses whose website is already fine, and saves each one as a lead with its address, phone, opening hours and why it's a good lead. They appear as pins on the Map, and the Master Agent replies with a list of where they are. The **Find new leads** button on Overview and **🔎 Find leads in this area** on the Map do the same thing. Finding leads doesn't use your Claude Pro limits.

Right after that, the **Research Agent** looks each new business up on the web, one at a time, through Claude Code on your Mac. It checks the owner, phone, email, address, hours, services, reviews and social pages, and warns you if the business already has a website. Everything it finds goes into the lead's **Business info**, and your agents can read all of it when you chat with them (ask about a business by name). **Emails come first:** the Research Agent's main job is finding a real email for each business, from places like Facebook, Instagram, Yelp, the BBB, booking pages and local directories. It saves only an email it actually saw online, along with the page it came from; it never guesses one. On the Map, a filled dot means the business has an email and a hollow ring means it doesn't yet. **✉️ With email only** (on by default) on the Map and Leads hides businesses without one. **✉️ Find emails** looks again for any that are missing. Say *"find 10 leads with emails"* and it keeps finding and researching businesses until 10 of them have an email (or nothing new is left nearby).

This part uses your Claude Pro limits. If you hit the limit, research pauses, and **🔍 Research all** on the Map starts it again later. You can also say "research Canyon Cafe" in chat.

### Choosing your area (📍 at the top)

The 📍 button at the top of every page sets the area you're working on. Type a city, ZIP code or address, pick a range in miles (5 to 100), and every page then only shows businesses inside that circle. The agents are told which area you picked, too. Switch between saved places any time, change the range with the slider, or pick **All areas** to see everything. Places are looked up with OpenStreetMap's free search (no account needed), and new leads are put on the map from their address automatically.

## Editing things

Everything in the app can be changed with buttons, and every change is saved to your database straight away.

- **✏️ Edit** opens a small form. Click **Save** to keep the changes or **Cancel** to leave things as they were.
- **🗑** deletes something. It asks you to click a second time, so nothing gets deleted by accident.
- **Leads:** Edit and delete buttons are on every row. Click a lead to change its stage, add notes, and edit or delete notes.
- **Websites:** change the name, tagline, template, color, status and QA score, or delete a site.
- **Sales:** write a new email draft, and edit, reject or delete drafts. Drag cards to change their stage.
- **Agents:** **Edit agent** changes an agent's name, job, color, status, current task and progress. While the simulation is running, it leaves an agent you edited alone for 15 minutes.
- **Finances:** add, edit or delete income and expenses.
- **Overview:** the numbers are worked out from your data, so they update by themselves. Click a number to jump to the tab where you can change what's behind it.

## Customer websites

Each demo website is a complete, clickable site built from that business's details: menu, about, services, gallery, reviews, opening hours with a live "Open now" badge, a map with directions, click-to-call, and a contact form. Messages sent through the form show up on the lead in your dashboard.

To change what a site shows, open the lead and click **Edit**. Fill in "About the business", "Services" and "Opening hours". Anything left empty uses a good default for that type of business.

## Chatting with your agents

Click the 💬 button (bottom right) or open any agent to chat with it. The agents run on **Claude Code on your Mac**, using the Claude Pro account you're signed in with, so there's no API key and no extra cost. Each message counts toward your normal Pro usage limits. Agents can see your live dashboard numbers. In chat they can only talk and can't change your data. Each agent's **Instructions** box controls how it thinks and talks.

If chat says Claude Code isn't signed in, open Terminal, type `claude`, and sign in with your Pro account.

## Settings (⚙️ top right)

- **Stripe payments:** paste your Stripe secret key to take card payments. In **Finances**, click **Request a payment** to make a payment link (one-time or monthly) and email it to a client. Click **Sync payments** and paid amounts are added to Finances automatically. Start with a test key (`sk_test_…`) and pay with the test card `4242 4242 4242 4242`. The key is stored only in `data/agency.db` on your Mac.
- **Start fresh:** type `RESET` and click **Reset everything to 0** to clear all the demo data. A backup copy is saved in `data/` first. **Bring back the demo data** does the opposite.

## Your data

- Everything is stored in `data/agency.db` (SQLite) on your Mac. It is not uploaded to GitHub.
- The app starts with **demo data** (128 leads, 12 websites, 3 customers) so you can see how it works.
- To start fresh with new demo data: `python3 app.py --reset`

## How it's built (for later)

- `app.py`: the server, database and demo data. Uses only Python's built-in libraries.
- `static/`: the dashboard itself (HTML, CSS and JavaScript, no build step).
  - `static/neural.js`: the animated agent network.
  - `static/vendor/leaflet/`: the map library ([Leaflet](https://leafletjs.com), BSD-2 license). Map tiles come from OpenStreetMap.
- `geo.py`: finds places on the map and measures distances.
- `lead_finder.py`: searches OpenStreetMap for businesses that need a website.
- Every lead with an email automatically gets a **demo website** (Design Agent) and a personal **outreach email draft** (Sales Agent), written from why it needs a site. They wait in **Sales**: **Open in Gmail** puts one in your Gmail drafts, and you press Send yourself. The **🪄 Build sites + draft emails** button (or telling the Master Agent "build sites and draft emails") does it for all leads at once. This is free and doesn't use your Claude Pro limits.
- **Design is done with [Impeccable](https://github.com/pbakaus/impeccable)** (Apache 2.0, in `.claude/skills/impeccable`). The **Design Agent** designs and codes each customer website with it from that business's own pages and facts, then Impeccable's design checker reviews the page (Websites shows what it flagged). Each build uses your Claude Pro limits and can take 10 to 20 minutes. If the **blender-to-web** skill is installed on your Mac (in `~/.claude/skills`) and Blender is installed, it may add a 3D hero where one truly fits. `PRODUCT.md` and `DESIGN.md` are the brief Impeccable reads for the dashboard.
- (Older demos:) the Design Agent tailors each demo to that business (its real services, menu or treatments, its own words, real reviews, a look that suits the trade) by reading their current website and pages through Claude Code. This uses your Claude Pro limits, about one session per website.
- **Making money:** set your setup fee and monthly price in ⚙️ Settings (default $499 + $49/month). Every email and each demo's **Claim this website** bar shows them. With Stripe connected, the button is a real checkout that charges the setup fee and starts the monthly plan. If someone hasn't replied 4 days after you send, the Sales Agent writes a follow-up draft.
- `site_check.py`: opens a business's own website (free) to see if it's out of date, and reads any email on it.
- `agent_ai.py`: agent chat and the Research Agent's web lookups, both through Claude Code.
- Agents: Master Agent (COO), Lead Finder, Research, Design, Development, Quality Control, Sales, Account Manager and Finance. Right now their activity is simulated; the next step is connecting them to real Claude Code work.

## Screenshots

| Overview | Sales |
| --- | --- |
| ![Overview](docs/screenshots/overview.jpg) | ![Sales](docs/screenshots/sales.jpg) |
| **Websites** | **Finances** |
| ![Websites](docs/screenshots/websites.jpg) | ![Finances](docs/screenshots/finances.jpg) |
