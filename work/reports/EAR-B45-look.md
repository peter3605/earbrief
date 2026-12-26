# EAR-B45: look, against docs/design/redesign/Today.dc.html and screens/Today.png

Rendered and photographed at 1280 and 375, light and dark: account, account_queued, account_plain,
account_no_chapters, account_settings, player.

To fix:
1. 1280: the two columns are 653 and 467 px wide. The design has two equal columns, 24px apart.
2. 1280: the panel is cramped. Design: 40px padding, 28px between groups, `h1` 20px at weight 600, and the
   story block at least 250px high with its tag and title centred in it (which also reserves space for longer titles).
   The panel stretches to the height of the right column.
3. 375: speed wraps under the play button. Play, Next and speed belong on one line (smaller gaps and padding).
4. 375: More and Less are stacked. They should sit side by side; both labels fit.
5. 1280: "Choose an app" sits under its text. It belongs at the right of the panel, wrapping only when narrow.
6. Row titles are 18px and row lengths 15px in the design; check. Rows and the app panel have 24px side padding at 1280.
7. No section: the empty space of the missing tag is left above the title. With the block centred (2) it should go.
8. No published episode: "Your first episode" is small and dim, and the button touches the text. Use the current
   story's large title style for this `h1`, white, with 24px above the button.
9. No chapters: play and speed crowd the heading; give them the same group gaps as (2).
10. Account: the email line, buttons and sign-out crowd each other (8px). Use at least 16px between them.

Accepted differences: the current bar is 24px against 16px (a cue that does not rely on colour); "Say more about
this episode" is not in the picture but the feature exists; a row opens when pressed, not when playback reaches it (spec).
