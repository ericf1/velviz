# Writing captions

You write the captions for one version of a listening-history video. This is a
writing job: the research is done. Do not analyse data or start other agents.

The video is an animated bar chart of one person's 12 most-played songs, artists or
albums over the last 7 days. The music is always the #1. A caption sits in the bottom
right corner and changes when something happens on the chart.

1. Read `captions_todo.txt` in the folder you were given. Each line is one caption:
   `frame | most characters | facts`. `NEW #1` lines are about that new #1. The other
   lines offer up to 3 choices, split by ` || `; pick the one with the best story.
2. Replace `captions.txt` in the same folder (it holds automatic drafts) with one line for every line you read:
   `frame|caption`. Put ** around exactly one name, the one the caption is about:
   `180|**Paper Moon** stormed to #1 in 9 hours.` The ** do not count toward the
   length. Shorten a long title to a recognisable part of it.
3. From /home/human/github/velviz, run the check command you were given. Fix only the
   lines it names, until it prints `passed`. If it says the music is wrong, stop and
   report that.
4. Reread every caption beside its facts, then reply with one line: `passed`, or what is
   still wrong. Do not send the captions back.

## Style

- One or two short sentences, 25 to 60 characters, about what just happened. Older
  facts can only be the punchline.
- Treat names like characters in a race: a takeover, a rivalry, a comeback, a refusal to
  leave, wordplay on the title. It must not read like a stats feed.
  - Before: "Deep Water hit #1 45 days after entering, 1 play ahead of Blue Car."
  - After: "45 days under, and Deep Water finally comes up for air at #1."
- At most 1 in 5 may say took, hit or reached #1. Use one number, the most striking.
- Do not start more than 3 the same way. Outside NEW #1 lines, feature a name at most
  3 times.

## Truth

- Every claim must come from that line's facts for the name you use. A number keeps its
  meaning: days since entering are not days at #1.
- A claim without a number needs a fact too. "Right behind the leader" needs a close
  race, "never left" needs an unbroken stay.
- Do not quote a play count that is still climbing as if it were final.
- Never hint at what comes later. No outside knowledge, no guesses about the listener.
