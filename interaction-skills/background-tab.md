# The hidden background tab

Your tab is a background tab the browser never shows (SKILL.md, Usage), and
pages behave differently there. Each section below comes from a real
incident on David's Macs. They moved here from his maps repo's rules on
2026-12-03 (across-machines#06 Q2).

## Clicks may not reach a focus-gated page

On 2026-11-13 (instabooks build 63) a header click on a feather page,
`/admin/timing`, landed once, then never again, in that tab and a fresh one,
with no action posted. Wrap the clicks in focus emulation, and turn it off in
a `finally`:

```python
cdp("Emulation.setFocusEmulationEnabled", enabled=True)
try:
    click_at_xy(x, y)
finally:
    cdp("Emulation.setFocusEmulationEnabled", enabled=False)
```

Check the server's log for the action's POST to tell a missed click from a
failed render.

## Click at the element's own centre, not a point off a screenshot

The screenshot you see is scaled: on David's display, CSS pixels are about
1.22 times the displayed image's, so a point read off it lands on another
element. Take the centre from the page instead, from the AX tree's box (Page
Workflow) or from `getBoundingClientRect()`:

```python
c = js("(() => { const r = document.querySelector('<selector>').getBoundingClientRect();"
       " return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
click_at_xy(c["x"], c["y"])
```

Instabooks build 140 opened the Due Date editor of a real sandbox invoice by
clicking a guessed point (2026-11-20). It was cancelled with Escape, and
nothing was sent.

## Timers are throttled, and lazy images never load

Timers in the tab run about once a second, so a React page can take a second
or more to show a click's result. Wait before you read the DOM, not just
after the click. `<img loading="lazy">` never loads there at all, even
scrolled into view (usaco_game build 18, 2026-11-26). Check an image with
`loading = 'eager'`, or don't make it lazy.

## A click may not focus a text field

A click on a text field may not focus it, even with focus emulation on, and
`cdp("Input.insertText", ...)` then types into whatever had focus. In
usaco_game build 19 (2026-11-26) a message meant for the Coach tab's box went
into the CodeMirror editor. Focus the field from the page, check it, then
type:

```python
js("document.querySelector('<field>').focus()")
print(js("document.activeElement.tagName"))  # INPUT or TEXTAREA before you type
cdp("Input.insertText", text="...")
```

## The 1Password popover after a sign-in

After a page signs in with a password, the automation profile's 1Password
extension puts a "save password" popover (`com-1password-notification`) over
the top of the page, and clicks there land on it. Remove it in that tab
before clicking (usaco_game build 15, 2026-11-25):

```python
js("document.querySelectorAll('com-1password-notification').forEach(e => e.remove())")
```

## `js()` returns values, not DOM nodes

`js("document.querySelector('.x')")` fails with "Object reference chain is
too long". Return a value instead: to wait for an element, poll
`js("!!document.querySelector('.x')")` (usaco_game build 15, 2026-11-25).
