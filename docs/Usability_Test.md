# Peer Usability Test (NFR-06, WBS-8.5)

**Status: not run yet.** The results below are blank until the sessions take place.

**Target:** five peer testers each add food, find a recipe, and create a shopping list within three minutes per task, without guidance.

## Setup

1. Load the demo data with `python manage.py seed functional --reset` in a disposable database, then start the app.
2. Recruit five people who are not on the project team and have not used the app.
3. Use a 360 px wide screen for at least two testers and a desktop screen for at least two.
4. Create a new account for each tester, log in, and open the home page before every task.
5. Record testers as T1–T5 only. Do not write down names or contact details.

## Running a session

Read this aloud:

> We are testing the app, not you. I will give you three short tasks. Please say what you are thinking as you go. I can't help during a task, but you can stop at any time.

Then read one task at a time. Start the timer when you finish reading it, and stop when the "done when" condition is met or the tester gives up. Do not name buttons or menus, and do not hint. If you have to help, record the task as failed.

| Task | Read to the tester | Done when |
| --- | --- | --- |
| A. Add food | "You just bought 500 grams of rice that expires in two months. Record it so the app knows you have it at home." | The rice appears in the tester's pantry with the right amount and date |
| B. Find a recipe | "Find a recipe that takes 30 minutes or less to prepare, and tell me what ingredients it needs." | The tester has a suitable recipe open and reads out its ingredients |
| C. Create a list | "You are going shopping. Make a list called Weekend with 1 litre of milk on it." | The list exists and contains 1 litre of milk |

After the last task, ask: "What was the most confusing part?" and "What would you change first?"

## Results

Time is in minutes and seconds. A task passes if it is finished within 3:00 without help.

| Tester | Date | Screen width | A time | A pass? | B time | B pass? | C time | C pass? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | | | | | | | | |
| T2 | | | | | | | | |
| T3 | | | | | | | | |
| T4 | | | | | | | | |
| T5 | | | | | | | | |

## Findings

| # | Tester | Task | What happened | Severity (high / medium / low) | Action |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## Responsive layout check

Checked December 22, 2026 in headless Chromium with seeded data: 30 page views, including pantry, recipe, shopping, consumption, and report pages, had no horizontal overflow at 360 px or 1280 px. This does not replace trying the app on a real phone.

## Conclusion

Complete after all five sessions: state whether every task met the target, and list the fixes made.
