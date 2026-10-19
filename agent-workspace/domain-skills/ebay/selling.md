# eBay — Researching Sold Prices and Creating Listings

Field-tested on ebay.com on 2026-10-18 through a logged-in local Brave instance
(`bh-agent <task> --instance ebay`).

## Sold comps need a login

`https://www.ebay.com/sch/i.html?_nkw=<query>&LH_Sold=1&LH_Complete=1&_ipg=60`
now redirects to sign-in when logged out. Use the persistent `ebay` instance and
let the user sign in once. Results are `ul.srp-results > li`; each card's
`innerText` lines start with `Sold <date>`, then the title, condition
(`Pre-Owned`, `Open Box`, ...), price, and format (`N bids`, `Buy It Now`,
`or Best Offer`). The first cards are often sponsored and lack `Sold`. A
two-price string such as `$55.24$64.99` is an accepted Best Offer (first) and
the asking price (second).

Model-number queries (`RR-MAIN-REP-WH`) return tight comps; generic queries pull
in accessories, so filter titles before computing a range.

## Listing flow

1. `https://www.ebay.com/sl/prelist/suggest` — textbox "Tell us what you're
   selling", then button "Search".
2. The identify page offers catalog products as buttons (name = product title
   plus specifics) and "Continue without match". Some queries first show
   category buttons instead; click one to reach the condition step.
3. Choose a condition radio (`New`, `Open box`, `Used`, `For parts or not
   working`) and "Continue to listing". This creates a draft at
   `/lstng?draftId=<id>&mode=AddItem`; drafts can be reopened at that URL and
   are listed at `/sh/lst/drafts`.

## Listing form mechanics

- Photos: `#fehelix-uploader` is a hidden multi-file input; use
  `DOM.setFileInputFiles`. The count text is `N out of 25 photos`. Choosing a
  catalog product adds a stock photo that your first upload replaces.
- Text fields: `input[name=title]` (80 chars), `textarea[name=itemConditionDescription]`,
  `input[name=startPrice]`, `majorWeight`/`minorWeight`, `packageLength`/
  `packageWidth`/`packageDepth`. Click, select all, Backspace, `Input.insertText`, Tab.
- Description is a contenteditable inside `iframe#se-rte-frame__summary`.
  Enter key events are swallowed, so paragraphs typed with Enter run together.
  Instead run `execCommand('selectAll')` and `execCommand('insertHTML', false,
  '<p>..</p>')` in the iframe document, wrapped in an IIFE (repeat `js()` calls
  share global scope), then dispatch `input`. It mirrors into
  `textarea[name=description]`, which is the value to verify.
- Item specifics: each field is a button named after the label (the last match
  is the dropdown). Opening it shows a textbox named "Enter your own" or
  "Search or enter your own…"; pick a `menuitemcheckbox` with the exact value
  or the button "Add custom value <value>". Suggested values are buttons named
  with the value. Do not click "Apply all" on AI-suggested specifics; they
  include wrong values (amperage, gangs) for electronics.
- Required specifics vary by category and only show up on submit as "Additional
  details are required: …". Headsets needed Color and Type; the "Other Smart
  Home Electronics" category needed Type.
- Item location and handling time live behind the button "Your settings -
  edit" (dialog with a "ZIP Code" textbox and "Done"). The change applies per
  listing.
- Auctions default with `input[name=immediatePay]` checked. Without a Buy It
  Now price, "List it" fails with "To require immediate payment, you must
  specify a Buy It Now price." Uncheck it first.
- Best Offer is `input[name=bestOfferEnabled]`; promotion is the "Toggle
  General" switch. Both default off.
- "List it" succeeds when the page shows "Your listing is now live" and
  `ID-<itemId>`; on failure the page top says "Looks like something is missing
  or invalid" and names the section.
- On your own listing's item page, "Place bid" is absent (seller view), which
  does not indicate a problem.
