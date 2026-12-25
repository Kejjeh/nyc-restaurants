# Design principles

How the two pages should look and behave. The opening comment of `docs/styles.css` gives the reasons for the look, and the comments in `app.js` and `venues.js` name the bug behind most rules.

Lines marked **(inferred)** were read from the code, not from anything the owner wrote. Owner: correct or delete them.

## Principles

1. **A count is a promise.** The number beside a filter, a quick view or a chart bar is exactly how many rows you get by pressing it.
2. **A second choice stays possible.** Ticking Manhattan must not turn Brooklyn to zero.
3. **An empty list names the cause.** A typo, a filter, a date after the season and a broken data file each get their own sentence.
4. **Where you were is worth keeping.** Filters, search, sort, view and how far you had read live in the address, so Back and a shared link work.
5. **A link lands on the restaurant,** not at the top of a long list.
6. **Charts are filters.** Pressing a bar narrows the list by it.
7. **Offer only what is possible.** The planner lists days the place can seat you, and nothing else.
8. **The list is the record.** Anything on the map is also in the list, with more detail.

## Look

- Paper with a trace of petrol teal. Red means a deadline and green means value.
- Numbers in the monospace face, like a price sticker. Words in the plain one.
- State shows in form as well as colour: a solid figure is checked, a dashed one marked "est." is a guess, a dash is unknown.
- System fonts only. Light and dark both work, and the visitor's choice beats the device's.
- Only search and the filter button stay pinned on a phone. The rest scrolls away.

## Always

- Build elements and set text. Never build HTML from data.
- Give focus back to the control that was just used after a redraw.
- A missing piece of page furniture costs that piece, never the list. A browser may hold an old page with a new script.
- Raise `?v=N` in both HTML files when a shared script or stylesheet changes.
- No framework, no build step, no chart library.
- Compare days as calendar dates. A date that does not exist is unknown.
