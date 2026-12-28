# SuryaWatch: temporary test site

This branch only holds a test copy of SuryaWatch for GitHub Pages, for use until the AWS site is up. The app itself is on the `suryawatch-latest` branch.

The same backend code runs in Python inside the visitor's browser ([Pyodide](https://pyodide.org)), so there is no server:

- Saved roofs and readings stay in that one browser. Links to them do not open on another device.
- AI photo reading and email alerts are off; readings are typed in.
- Weather and sunlight are live, from Open-Meteo and NASA POWER.

To rebuild after a change: `python temp-site/build.py origin/suryawatch-latest`, then commit and push.

To remove the site: delete this branch, or turn off Pages in the repository settings.
