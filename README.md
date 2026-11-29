# Agency Command Center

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
| **Sales** | Drag businesses through Discovered → Qualified → Demo created → Contacted → Converted. Outreach emails wait here for your approval. Approving opens the email **as a draft in your own mail app**; nothing is ever sent for you. |
| **Agents** | The futuristic neural workspace. The Master Agent sits in the middle of your 8 specialist agents, connected by glowing "strings of memory". When work moves from one agent to another, a pulse of light travels along the string. Click an agent to see what it's doing, activate it or put it on standby. |
| **Finances** | Revenue, expenses, profit and recurring income, a 6-month chart, and a place to add income or expenses. |

The **Live** button in the top right turns the agent activity simulation on or off.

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

## Your data

- Everything is stored in `data/agency.db` (SQLite) on your Mac. It is not uploaded to GitHub.
- The app starts with **demo data** (128 leads, 12 websites, 3 customers) so you can see how it works.
- To start fresh with new demo data: `python3 app.py --reset`

## How it's built (for later)

- `app.py`: the server, database and demo data. Uses only Python's built-in libraries.
- `static/`: the dashboard itself (HTML, CSS and JavaScript, no build step).
  - `static/neural.js`: the animated agent network.
- Agents: Master Agent (COO), Lead Finder, Research, Design, Development, Quality Control, Sales, Account Manager and Finance. Right now their activity is simulated; the next step is connecting them to real Claude Code work.

## Screenshots

| Overview | Sales |
| --- | --- |
| ![Overview](docs/screenshots/overview.jpg) | ![Sales](docs/screenshots/sales.jpg) |
| **Websites** | **Finances** |
| ![Websites](docs/screenshots/websites.jpg) | ![Finances](docs/screenshots/finances.jpg) |
