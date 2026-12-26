# EAR-B46: comparison with the design

Compared with `docs/design/redesign/screens/AppMix.png` (an iPhone screen; the web adapts it).
Rendered and photographed at 1280 and 375, light and dark: account_mix, _empty, _error, _imported.
No sideways scroll. Chips, switches, field and button match.

Fixed before the test round:
1. 1280: a large hole under Topics when a listener has said several things. Stack Topics, Podcasts and
   Time zone in the left column and give "In your own words" the whole right column. Keep the DOM order
   (Topics, words, podcasts, time zone), which is the order at 375.
2. Both widths: the first panel, and an alert, sit too close under `h1`. Use 24px at 1280 and 20px at 375.
3. The zone is named twice in raw form. Drop the sentence "Your time zone is ..."; the select shows it.
4. `?done=shows-known` is untrue at the 300 cap. Say "There was nothing new to add from that list."

Accepted differences: a tick on chosen chips (not colour alone); chips keep a border; "Save topics" button
and separate panels, because the web form works without JavaScript; the words are grouped by what was typed;
no mini player or tab bar on the web; Settings is "Account" in the navigation.
