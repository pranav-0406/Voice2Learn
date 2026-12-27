# Adding a lesson

Lessons are text files in `server/lessons`, one for each subject. Add a lesson to the end of a file and restart the app. If a line is wrong, the app stops and names the file and line.

```text
# science-shadows | Shadows
= pic:🌞 | how shadows form
Light travels in straight lines. When something blocks it, the dark shape behind is a shadow.
? Where have you seen your shadow today?
Q What makes a shadow?
+ Something blocking light
- Light bending round corners
- Dark coloured air
~ Think about what stands between the sun and the ground.
! Light cannot pass through the object, so the place behind it stays dark.
```

| Line starts with | Meaning |
| --- | --- |
| `#` | Lesson id, then its title. Never change an id that learners have used, because their answers are saved under it. |
| `=` | Starts a part: its picture, then a short name |
| nothing | What the tutor teaches in that part |
| `?` | A friendly question that ends the part. It is not marked. |
| `Q` | A quiz question |
| `+` and two `-` | The right answer and two wrong ones. The app spreads the right answers over A, B and C. |
| `~` | The hint. It must not contain the answer. |
| `!` | Why the answer is right |

A picture is one of `mixed`, `solid`, `liquid`, `gas`, `change`, `orbit` or `swing`, or `pic:` and an emoji, or `text:` and a few characters. Maths drawings are `draw:` and one of `lakh`, `million`, `order`, `variable`, `expression`, `pattern`, `ratio`, `proportion`, `unit`, `lines`, `parallel`, `angles`, `data`, `tally`, `bars`, `outfits`, `tree`, `product` or `units`. A new drawing goes in `web/diagrams.js`.

You can also open **Progress**, then **Make a lesson**, and paste your own text. The language model writes a draft in this format, and you check and change it before adding it. These lessons are kept in `data/lessons` on this computer.

Add `| draft` after the title of a lesson that no teacher has checked. The tutor says so when it opens, and never suggests it.

Write for the ear: short sentences, and no brackets or abbreviations. Run `pytest` afterwards. Update the lesson and question counts in `tests/test_rules.py`.

The present lessons were rewritten from the topics of the first Voice2Learn app. A teacher has not reviewed them.
