"""Understands requests that are not one of the known phrases, from their parts and the screen.

`interpreter.py` runs first and knows exact wording. This module gets what is left, for example
"my teacher told us to study about plants, so can you open that chapter". It works in five steps:

1. Cut the sentence into parts, and drop what the learner took back.
2. Sort the parts: a request, a reason for it, or something somebody else said.
3. Find ideas in each part: actions (open, read, repeat), things (chapter, quiz, paragraph) and
   details (which subject, chapter number, topic or option).
4. Compare the ideas with FRAMES. A frame is a set of ideas that together mean one command, in
   any order. The frame with the most ideas wins. If two commands are equally good, nothing runs.
5. Count the words that no idea explains. Too many of them, and nothing runs.

What this can start is limited. An answer is sent, and a learner is signed out, only by a clear
"yes" to the app's own question, in which every single word is known (`_AGREEING`). Everything
else here can be undone. These are rules, and not a trained model.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Literal

from app.voice.interpreter import NEEDS_PLAIN_WORDS, Interpretation, clauses_of, interpret_text, normalise, without_repeats
from app.voice.navigation import unclear_navigation

Screen = Literal["home", "lesson", "quiz", "progress"]


@dataclass(frozen=True)
class Topic:
    """One chapter, and the words that belong to it and to no other chapter."""

    subject: str
    number: int
    title: str
    words: frozenset[str]
    taught: frozenset[str] = frozenset()  # Words of the lesson text, such as "photosynthesis".


@dataclass(frozen=True)
class Scene:
    """What the learner sees, and what the app has just asked."""

    screen: Screen = "home"
    reading: Literal["idle", "speaking", "listening", "paused"] = "idle"
    asked: Literal["submit", "sign_out"] | None = None
    question: str = ""
    choices: tuple[str, ...] = ()
    question_open: bool = False
    failed: bool = False
    topics: tuple[Topic, ...] = ()

    @property
    def is_reading(self) -> bool:
        return self.reading in ("speaking", "listening")


# --- Words ---------------------------------------------------------------------------------------

_NUMBERS = {
    "one": 1, "first": 1, "two": 2, "second": 2, "three": 3, "third": 3, "four": 4, "fourth": 4,
    "five": 5, "fifth": 5, "six": 6, "sixth": 6, "seven": 7, "seventh": 7, "eight": 8, "eighth": 8,
    "nine": 9, "ninth": 9, "ten": 10, "tenth": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6, "7th": 7, "8th": 8,
}
_ORDINAL = r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|\d(?:st|nd|rd|th))"
_NUMBER = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen)"

SUBJECT_NAMES = {
    "social_science": "social science", "mathematics": "maths", "english": "english", "science": "science",
}
_SUBJECTS = {
    "social_science": r"social science|social studies|social|history|geography|civics",
    "mathematics": r"mathematics|maths|math",
    "english": r"english",
    "science": r"science",
}

# What recognition often writes for these words. Each is replaced only next to a word that makes
# the meaning clear.
_MISHEARD = (
    (re.compile(r"\breed(?= (?:the|this|it|that|out|me|lesson|question|option|again)\b)"), "read"),
    (re.compile(r"\b(?:signs|sign|sience|scions)(?= (?:chapter|unit|lesson|quiz)\b)"), "science"),
    (re.compile(r"\b(?:mats|meths|mass|match|max)(?= (?:chapter|unit|lesson|quiz)\b)"), "maths"),
    (re.compile(r"\b(scroll|move|go) (?:town|done|dawn)\b"), r"\1 down"),
    (re.compile(r"\b(?:quit|quick|kiss|quizz|queues)(?= (?:on|in|for) (?:science|maths?|english|social)\b)"), "quiz"),
    (re.compile(r"\b(?:some mitt?|sub mitt?|summit|some meet)\b(?= (?:my|the|it|this|answer)\b)"), "submit"),
    (re.compile(r"\bscroll (?:hire|fire|hier)\b"), "scroll higher"),
    (re.compile(r"\b(less on|chap ter|para graph|pro gress|quest ion|op tion|sub mit|dash board)\b"), lambda heard: heard[1].replace(" ", "")),
    (re.compile(r"\bnext (?:quest shun|questions)\b"), "next question"),
)

# "Any option but B" leaves B out. "Move the words up" shows what is lower on the page.
_REWORDED = (
    (re.compile(r"\b(any|anything|everything|all|nothing)((?: \w+)?) but\b"), r"\1\2 except"),
    (re.compile(r"\b(move|bring|push|pull|scroll) (?:them|it|(?:the|these|those) (?:words|text|lines|options)) up\b"), r"\1 down"),
)

# An idea is a word or a few words with one meaning. The longest match at a place counts.
_IDEAS: dict[str, str] = {
    # Actions
    "OPEN": (
        r"open(?:ing)?|go(?:ing)?(?: back)?(?: in)?to|go for|go|take(?: me| us)?(?: back)?(?: to)?|bring(?: me| up)?|get(?: me)?(?: back)?(?: to| into)?"
        r"|move(?: me| us)?(?: on)?(?: to)?|switch(?: me)?(?: over)?(?: to)?|put(?: on)?|start(?:ing)?|begin|visit|enter|launch"
        r"|do(?:ing)?|try|attempt|jump(?: to)?|come(?: back)?(?: to)?|return(?: me)?(?: to)?|head (?:over )?(?:to|back)|give(?: me)?|(?:can|could|may) i have|send me"
    ),
    "STUDY": r"stud(?:y|ying)|learn(?:ing)?(?: about)?|revis(?:e|ing)|go through|go over|look through|brush up|mug(?:ging)? up|prepare|practi[sc]e|work on",
    "SHOW": r"show(?: me| us)?|see|view|display|look at|look|find(?: out)?|check",
    "READ": (
        r"read(?:ing)?(?: out| aloud)?(?: loud(?:ly)?)?|say|speak(?: out)?|recite|narrate|hear|listen(?:ing)?(?: to)?|tell(?:ing)?(?: me| us)?"
        r"|out loud|aloud|(?:in|with) your voice"
    ),
    "STOP": (
        r"stop(?:ped|ping)?|halt|quit|leave|exit|close|get out(?: of)?|come out(?: of)?|end|enough|(?:be|keep) quiet|silence"
        r"|(?:don't|do not) (?:want|need) (?:you )?to (?:talk|read|speak|hear)\w*(?: any ?more| now)?|no more (?:reading|talking|speaking)"
        r"|(?:stop|don't|do not) (?:talk|speak)(?:ing)?(?: any ?more| now)?|(?:turn |switch |put )?off (?:the |your )?(?:reading|sound|speaking|talking)"
    ),
    "WAIT": (
        r"wait|pause|hold on|hold it|hang on|hold|a break|(?:1|one|a|just a) (?:minute|min|moment|second|sec)"
        rf"|(?:for )?(?:some|a few|few|{_NUMBER}) (?:minutes|mins|moments|seconds|secs|minute|min)"
        r"|(?:for )?some ?time|for a (?:while|bit|minute|moment)|for now"
    ),
    "CONTINUE": r"continue|carry on|go on|keep (?:going|reading|on)|resume|proceed|go ahead",
    "AGAIN": r"again|once more|1 more time|one more time|another time|repeat(?: it| that)?|re ?read|1 more once|once again|twice",
    "SKIP": r"skip(?: over| past)?|leave(?: out| this| that| it)?|jump over|pass over|ignore|miss out",
    "FROM_START": (
        r"(?:right )?from (?:the )?(?:very |right )?(?:beginning|start|top|starting|first)(?: again)?|all over(?: again)?|start over|from scratch"
        r"|from line 1"
    ),
    "SUBMIT": r"submit(?: it)?|send(?: it)?(?: in| off)?|hand(?: it)? in|turn(?: it)? in|finali[sz]e|lock(?: it)?(?: in)?",
    "CHOOSE": (
        r"choose|select|pick|mark|tick|go(?:ing)? with|go(?:ing)? for|settle (?:on|for)|answer (?:is|must be|should be|would be|will be|has to be|could be)"
        r"|(?:it|that|this) (?:is|must be|should be|would be|will be|has to be)|it's|change(?: it| that| my answer| the answer)? to|switch(?: it| my answer)? to"
        r"|my answer|the answer|final answer|make it|put(?:ting)?|take|i want(?! to| you)|i'll have|i(?: would| will|'ll|'d)? say"
    ),
    "EXPLAIN": r"explain(?: it| that| this)?|make (?:it|that|this) (?:easier|simpler|clear(?:er)?)|in (?:a )?simpler (?:way|words)|in easy words|simplify",
    "SCROLL": r"scroll(?:ing)?|move (?:the |this )?(?:page|screen)|move|slide|roll",
    # Things
    "HOME": (
        r"home ?page|home screen|(?<!at )(?<!from )home|dashboard|main (?:page|menu|screen)|(?:first|front|start|starting|opening) (?:page|screen)"
        r"|page with (?:all )?(?:the |my )?(?:\w+ )?subjects|list of (?:all )?(?:the |my )?subjects|(?:all|other) (?:the |my )?subjects|subjects(?: page)?"
    ),
    "PROGRESS": (
        r"progress(?: page| report)?|marks|scores?|points|results?|report(?: card)?|performance|stars|how (?:much|many|well|good|far)[\w ]* (?:i|i've|i'm|we)\b"
        r"(?: (?:have|am|had|did))?(?: been)?(?: (?:done|doing|did|got|gotten|scored|score|learnt|learned|finished|completed|performed|performing|improved|come))?"
        r"|(?:how|what) (?:i|we) (?:did|got|scored|am doing|have done)"
    ),
    "TEST_ME": r"(?:test|check|quiz)(?:ing)? (?:myself|my ?self|me|us|what i (?:know|learnt|learned))|(?:ask|give) me (?:some |a few |the )?questions"
        r"|(?:see|check|find out) (?:if|whether|how (?:many|much)) (?:i )?(?:can )?(?:get|answer|know|remember)(?: (?:the|it|them|all|any|anything|everything|questions?|right|correct|correctly))*",
    "QUIZ": r"quiz(?:zes)?(?: page)?|tests?|(?:some |a few |few )?(?:practice )?questions|mcqs?|exercises?",
    "QUESTION": r"questions?|what (?:is|was) being asked|what (?:it|they|he|she) (?:is|are) asking|what (?:is|does) (?:this|the|that) question (?:asking|ask|saying|say|mean)",
    "OPTIONS": r"options|choices|answers|all (?:the )?(?:four|4)|all (?:the )?option",
    "OPTION": r"option|choice",
    "ANSWER": r"(?:my |the |this )?answer|what i (?:chose|picked|selected|have chosen|have picked)|my (?:choice|pick|selection)|which (?:1|one|option|answer)? ?(?:did )?(?:i|you) (?:chose|choose|pick|picked|select|selected|take|took|mark|marked|heard|said)(?: for me)?",
    "FORGOT": r"(?:i )?(?:forgot|forgotten|(?:don't|do not|can't|cannot) remember)",
    "WHY": (
        r"explanation|the reason|reason|why[\w' ]*(?:wrong|right|correct|incorrect|mistake)|how[\w' ]*(?:wrong|correct answer)"
        r"|what (?:i did|did i do|went) wrong|what (?:was|is) my mistake|(?:the |my )?(?:correct|right) answer"
    ),
    "SUBMIT_BUTTON": r"submit button|button|(?:thing|place|option) to (?:give|send|submit|press)",
    "CHAPTERS": r"chapters|lessons|units|chapter (?:list|names)|(?:list|names) of (?:all )?(?:the )?chapters",
    "ONE": r"1|one",
    "CHAPTER": r"chapter|unit",
    "LESSON": r"lesson|story|poem",
    "IDEA": r"ideas?|concepts?|topics?",
    "PARAGRAPH": r"paragraph|para|passage|part|portion|bit|piece|point|section you (?:just )?read",
    "SENTENCE": r"sentence|line|last words",
    "SECTION": r"section|heading",
    "PAGE": r"(?:the |this )?(?:page|screen)",
    "HERE": r"on (?:the |this |my )?(?:screen|page)|(?:what|whatever)(?: all)? (?:(?:is|are) (?:written|there|here|shown|visible)(?: here| there)?|i can see|i see|it says)(?: here| there)?|visible|written here|(?:what|whatever)(?: \w+)? is in front of me",
    # Details
    "DOWN": r"down(?:wards?)?|below|lower|further(?: down)?|under(?:neath)?",
    "UP": r"up(?:wards?)?|above|higher",
    "CUT_OFF": (
        r"(?:is |are )?(?:hiding|hidden|cut off|cut in half|half cut|going (?:down |out )?(?:below|under)(?: the (?:screen|page))?|not fully (?:shown|visible))"
        r"|(?:can't|cannot|can not|don't) see (?:the )?(?:rest|bottom|end|remaining|full|whole|below)(?: (?:of|thing|part|page|1|one))?"
        r"|(?:can )?(?:only )?see (?:only )?(?:up ?to|till|until|half|the top(?: half| part)?(?: of (?:it|this|that))?)"
    ),
    "BOTTOM": r"(?:the )?(?:very )?bottom(?: of (?:the |this )?page)?|(?:the )?(?:very )?end(?: of (?:the |this )?page)?|last part of (?:the |this )?page",
    "TOP": r"(?:the )?(?:very )?top(?: of (?:the |this )?page)?|(?:the )?beginning of (?:the |this )?page",
    "LITTLE": r"(?:a )?(?:little|bit|small)(?: bit)?(?: more)?|slightly|a few lines",
    "NEXT": r"what (?:comes|is) (?:next|after(?: (?:it|this|that))?)|next(?: 1| one)?|ahead|forward|(?:1|one|the 1|the one)? ?(?:that comes |coming )?after (?:this|it|that)(?: 1| one)?|following|another|a new|a different|new|upcoming",
    "PREVIOUS": r"previous(?: 1| one)?|(?:1|one|the 1|the one)? ?(?:that came |just )?before (?:this|it|that)(?: 1| one)?|earlier",
    "LAST": r"last",
    "BACK": r"back|return",
    "SLOW": (
        r"gently|slow(?:er|ly)?(?: down)?|(?:too|so|very|bit|little) (?:fast|quick(?:ly)?)(?: for me)?|reduce (?:the |your )?speed|less fast|not so fast|less speed"
        r"|(?:in|with|at) (?:a )?(?:low|less|slow|slower) (?:speed|way)|before i (?:can |could |even )?(?:finish|write|catch|complete)(?: writing| reading)?"
    ),
    "FAST": r"fast(?:er|ly)?|quick(?:er|ly)?|speed(?: it)? up|(?:too|so|very|bit|little) slow(?:ly)?(?: for me)?|increase (?:the |your )?speed|hurry(?: up)?|fall(?:ing)? asleep",
    "NORMAL": r"normal(?:ly)?(?: speed)?|usual speed|regular speed|as before|original speed|(?:how|like|as|the way) (?:it|you|your voice) (?:was|were|spoke)(?: (?:at first|before|earlier|originally|in the beginning))?",
    "ONLY": r"only|just|alone",
    # Whole meanings
    "WHERE_I_WAS": (
        r"(?:from )?(?:the (?:place|part|point|spot|lesson|chapter|page|1|one) )?(?:where|that|which|what)?(?: ever)? ?(?:i|we|you) (?:had |have )?(?:last )?"
        r"(?:left(?: off| it)?|stopped|paused)(?: (?:reading|studying|doing|learning|on|in|at))?(?: (?:last time|yesterday|before|earlier|last))?"
        r"|(?:from )?(?:the (?:place|part|point|spot|lesson|chapter|page|1|one) )?(?:where|that|which|what) (?:i|we|you) (?:was|were)(?: (?:reading|studying|doing|learning|on|in|at))?(?: (?:last time|yesterday))?"
        r"|(?:i|we) (?:was|were) (?:reading|studying|doing|learning)(?: something| a lesson| it)?(?: (?:last time|yesterday|before|earlier|last))?"
        r"|in the middle of(?: a| the| my)?(?: lesson| chapter)?|left ?off|last (?:lesson|time)|same (?:lesson|place|chapter)|my (?:old |last |unfinished )?lesson|unfinished"
    ),
    "BEFORE_HERE": r"where i was (?:before|earlier)|(?:the )?page i was (?:on|in) before|before i (?:came|opened)(?: \w+){0,2}",
    "HINT": r"help me (?:a )?(?:little|bit)(?: bit)?|hints?|clues?|(?:some |a )?(?:small |little )?help(?: me)? (?:with|on|for|in) (?:this|the) (?:question|1|one)|(?:some|a|any) (?:small |little |bit of )?help|a tip|tips?",
    "HELP": (
        r"what(?: all)?(?: (?:things?|commands?|words?))?(?: (?:can|could|should|do|are|must))?(?: the things)?(?: that)? ?(?:i|you|we)(?: (?:can|could|should|am|are|have to))?"
        r"(?: able to| allowed to| supposed to)?(?: to)? (?:say|ask|speak|do|tell|use)(?: (?:you|here|now|next|with (?:you|this)))?"
        r"|(?:i )?(?:don't|do not) know (?:what|how) (?:to|i(?: am|'m| can| should| have to)?(?: supposed to)?) (?:say|do|use|ask|speak)(?: (?:to you|with you|this|it|here|now))*"
        r"|commands?|instructions|how (?:do i|does this|to|can i|do you|should i) (?:use|work)(?: (?:this|it|you))?|how (?:this|it) works"
    ),
    "SIGN_OUT": r"(?:log|sign)(?:ging|ing)?(?: me| us)? ?(?:out|off)(?: of (?:this|the|my) (?:computer|account|website|app|page))?|logout|signout|(?:close|exit|leave|get out of|come out of) (?:my|this) (?:account|profile|login)|(?:take|remove) my name(?: (?:out|off))?",
    "MIC_OFF": (
        r"(?:stop|quit) (?:listening|hearing)(?: to)?(?: me| us)?|(?:turn|switch|put)(?: off)? (?:the |your |my )?(?:mic(?:rophone)?|voice|listening)(?: control)?(?: off)?"
        r"|(?:mic(?:rophone)?|voice)(?: control)? off|(?:don't|do not) (?:hear|listen)(?: to)? (?:us|me)"
    ),
    "NOT_LOADED": (
        r"(?:not|isn't|is not|didn't|did not|doesn't|won't|hasn't|never)(?: \w+)? ?(?:com(?:e|ing)|load(?:ed|ing)?|open(?:ed|ing)?|work(?:ing|ed)?|show(?:n|ing)?)"
        r"(?: at all| properly)?|(?:an |some |this )?(?:error|problem)|failed|nothing (?:came|is coming|happened|opened|loaded)|stuck|blank|what (?:happened|went wrong)"
    ),
    "RELOAD": r"reload(?: it| the page| this page)?|refresh(?: it| the page| this page)?|retry|try(?: to)?(?: (?:open|load)(?:ing)?)?(?: (?:it|that|this|the lesson|the page))?(?: 1 more time| one more time| once more| again)|load",
    "NOT_CLEAR": (
        r"(?:did not|didn't|do not|don't|could not|couldn't|cannot|can't|not able to|unable to|was not|wasn't|not|never)(?: \w+)? ?"
        r"(?:understand(?:ing)?|understood|follow(?:ing)?|get(?:ting)?|got|hear|heard|catch|caught|listening|listen|clear|paying attention)"
        r"(?: (?:it|that|you|this|a word|anything|what you (?:said|read)))?(?: (?:properly|clearly|well|fully|correctly))?|missed|over my head|lost me|(?:can't|cannot|could not|couldn't) read|heard nothing|(?:hardly|barely) (?:hear|heard|understood)"
        r"|(?:did not|didn't|not) (?:go|going|get|getting) (?:in|inside|into) my (?:head|brain)|confus(?:ed|ing)|too (?:hard|difficult|tough)"
    ),
    "KNOWN": r"(?:(?:i|we|i've|we've)(?: have)? (?:already )?|already )(?:know|learnt|learned|studied|finished|completed|understood|read|done)(?: (?:it|this|that))?(?: (?:already|fully|well|very well|nicely))?|(?:sir|miss|teacher) already (?:did|taught|finished|covered)(?: (?:it|this|that))?|no need (?:of |for )?(?:this|that|it|me)|i'm done with|am done with|done with|finished with",
}
_IDEAS["AWAY"] = r"(?:i )?(?:have to|need to|must) go(?: and (?:see|check|help|eat))?(?! (?:to|with|for|back|on|through))|(?:can't|cannot|don't want to) (?:listen|hear)(?: to)?(?: (?:it|this|you))? (?:any ?more|any longer|more)|i(?: will|'ll) (?:come|be) (?:right )?back(?: soon)?|be right back|(?:somebody|someone) is (?:at the door|calling(?: me)?)|is calling me"
IDEA_NAMES = frozenset(_IDEAS) | {"SUBJECT", "NUMBERED", "TOPIC", "TITLE", "WHICH", "ASKING", "IT"}
_IDEA_PATTERNS = {name: re.compile(rf"\b(?:{words})(?![\w'])") for name, words in _IDEAS.items()}

# Words that say nothing about what is wanted. They need no idea to explain them.
_PLAIN = frozenset(
    """better curious other a an the this that these those it its it's i i'm i'll i'd i've me my mine myself we us our you your yours he she they them
    is are am was were be been being do does did have has had will would can could should may might shall must
    to of in on at for from with by about into onto over out off as than there here where which what who whose
    and or but so then also too very really quite just only even still now today tonight tomorrow yesterday please kindly
    ok okay yes yeah well hey hello hi sir madam ma'am miss teacher na da ya la dear
    thanks thank not no some any all every each whole full entire complete more most much many lot lots few
    one 1 ones thing things stuff kind sort time times moment way bit little small
    want wanted need like love wish hope think feel feeling guess believe suppose going gonna let lets let's
    actually maybe perhaps probably anyway basically mean say said tell able done ready if when because since while
    good nice fine great right correct sure properly clearly well fully again itself pannu panna venum konjam
    website app computer laptop system site voice speech class term book portion exam test homework
    brother sister uncle aunty aunt cousin friend friends grandfather grandmother father mother baby
    already trying try finish finished word words till until far anywhere somewhere everywhere anything thank amma ma sir's doubt sorry
    next week day after before later soon first once up put give get make see know remember
    pls plz same own long big new old interesting enough""".split()
)

_REQUESTING = re.compile(
    r"\b(?:please|kindly|(?:can|could|will|would) you|(?:can|could|may|shall|should) (?:i|we)|(?:i|we) (?:really |just |now |only |also |still )*(?:want|need|wish|(?:would|'d) (?:really |rather )?(?:like|love|prefer))(?: you)?(?: to)?"
    r"|(?:i|we)(?:'d| would) (?:really |much )?rather|i'd (?:really )?(?:like|love|prefer)|let(?:'s| us| me)|you (?:can|may|could|should|have to)|(?:it's|it is) time (?:to|for)"
    r"|(?:i|we) (?:think (?:i|we) )?(?:should|must|have to|am going to|will)|we can|we could|i'm going to|better|help me|i feel like|(?:i am|i'm) (?:\w+ )?(?:ready|curious|wondering)|how about|what about|why don't (?:you|we))\b"
)
# What another person said or did is never a request to the app.
_REPORTING = re.compile(
    r"\b(?:(?:he|she|they|mom|mum|mummy|amma|dad|daddy|appa|sister|brother|friend|teacher|miss|sir|everyone|somebody|someone|\w+'s?)(?: \w+)? "
    r"(?:said|says|say|told|tells|asked|asks|is saying|was saying|is asking|was asking|thinks|wants|wanted|chose|picked|is calling|called)"
    r"|(?:did|have|has|had|do) (?:you|he|she|they) (?:\w+ )?(?:submit|finish|do|read|open|choose|eat|bring|send|take|see)\w*)\b"
)
# "Mummy, please bring me some water" is not for the app. "Mummy is calling me" may give a reason.
_TO_FAMILY = re.compile(
    r"^(?:(?:hey|wait|ok|okay|yes|no|one minute|1 minute|coming) )*(?:amma|appa|mom|mum|mummy|mama|dad|daddy|papa|akka|anna|thatha|paati|grandma|grandpa)\b"
    r"(?!'s| (?:is|was|and|or|has|had|will|says?|said|told|tells|asked|asks|wants|wanted|needs|gave|came|called|thinks)\b)"
)
# "Can I say scroll down?" asks how to talk to the app, and "what happens if I submit" what it does.
_ABOUT_TALKING = re.compile(
    r"\b(?:(?:can|could|should|do|must|shall) i (?:have to |need to |also )?say|what (?:will |would )?happens? (?:if|when)|(?:what is|what's) the difference between (?=[\w ]*\b(?:next|previous|read|repeat|skip|say|saying|chapter|idea|option|question|submit|pause|stop)\b)|how (?:do|can|to|should) (?:i )?(?:say|choose|submit|open|use))\b"
)
_SAYING = re.compile(r"\b(?:said|says|say|told(?: me| us)?|tells(?: me| us)?|asked(?: me| us)?|saying|shouted|shouting)(?: that| to)?$")
_REFUSING = re.compile(r"\b(?:not|never|don't|dont|do not|didn't|won't|wouldn't|can't|cannot|isn't|aren't|wasn't|shouldn't|without|no|nor|neither|except|instead of|rather than|nothing|any ?more|(?:by |do it )?myself|(?:on )?my own)\b")
_HESITATING = re.compile(
    r"\b(?:not (?:\w+ )?(?:sure|certain|ready|yet|now)|(?:let me|have to|need to|want to) (?:\w+ )?(?:think|check|see|look|read)|think (?:about it|again|more|for)|rather not"
    r"|wait|hold on|hang on|before you|never mind|(?:not|haven't) (?:\w+ )?(?:finished|done|going|leaving)|stay|remain|keep me|chang(?:e|ed|ing)|confused|doubt|different|another|stop|leave it|later|maybe|thinking)\b"
)
_ASKING = re.compile(r"^(?!do not\b|does not\b|did not\b)(?:what|why|how|when|where|who|whose|which|is|are|was|were|does|do|did|has|have|should|am)\b")
_WONDERING = re.compile(
    r"\b(?:tell(?: me| us)?|explain(?: to (?:me|us))?|(?:want|like|love|need) to know|wondering|wanted to (?:know|ask)|know|understand|teach (?:me|us)|ask(?: you)?|question is|doubt is|help me understand) "
    r"(?:about |that )?(?=(?:what|why|how|when|where|who|which)\b)"
)
_TELL_ABOUT = re.compile(r"\b(?:tell (?:me|us)(?: \w+)? about|explain(?: to (?:me|us))?(?: about)?|what about|know (?:more )?about|teach (?:me|us)(?: about)?|(?:meaning|definition) of) (?=\w)")

# Joins parts of a sentence. After these a reason follows, and after the others another request.
_REASON_JOINS = (
    "because|cause|since|as|(?<!see )(?<!check )(?<!out )if|when|while|until|till|although|even though|unless"
    # "The one before this" is a place, and "before I send it" says when.
    r"|(?<!one )(?<!1 )(?<!just )(?<!lesson )(?<!chapter )(?<!page )(?<!paragraph )(?<!part )(?:before|after)"
)
_JOINS = re.compile(
    rf"\b(?P<join>{_REASON_JOINS}|so that|so|but|and then|and also|and|then|also|or)\b(?= \w)(?! (?:that|this|well|much|many|far|fast|slow|quickly|slowly|it|i left|i stopped|on|1|one|i (?:can |could |even )*(?:finish|write|catch|complete))\b)"
)

# --- Agreeing ------------------------------------------------------------------------------------

_YES = r"(?:yes|yeah|yep|yup|ya|yah|sure|ok yes|okay yes)"
# Every word of a "yes" has to be one of these. "Yes amma, I am studying" is not an answer to the app.
_AGREEING = {
    "submit": frozenset(
        """yes yeah yep yup ya yah sure ok okay please submit it that is that's the my this answer send go ahead and i am i'm
        want to give do so final correct right confirm now fine for me you can with option quite very really pretty about put in it's finished done only
        thank thanks ma miss sir""".split()
    ),
    "sign_out": frozenset(
        """yes yeah yep yup ya yah sure ok okay please sign log logout signout me out off do it go ahead and i am i'm want to
        now that is that's right correct confirm fine you can done for today so finished leave the my this account it of take going sleep exit bye thank thanks ma miss sir day""".split()
    ),
}


# "Yes, you can sign me out, my father is calling" says it twice. Sending an answer cannot be undone,
# so there every word still counts.
_SIGN_ME_OUT = re.compile(rf"^{_YES}\b.*\b(?:you can|please|just|want to) (?:log|sign) (?:me )?(?:out|off)\b")


def _agrees(text: str, asked: str) -> bool:
    words = text.split()
    if asked == "sign_out" and _SIGN_ME_OUT.search(text) and not (_REFUSING.search(text) or _HESITATING.search(text) or _REPORTING.search(text)):
        return True
    return (
        bool(re.match(rf"{_YES}\b", text))
        and len(words) <= 20
        and all(word in _AGREEING[asked] for word in words)
    )


# --- Frames --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Frame:
    command: str
    ideas: frozenset[str]
    screens: tuple[str, ...] = ()
    # "home", "lesson", "quiz" and "progress" are screens. The rest are states, see `_states`.
    reason: bool = False  # Also counts when it is only a reason: "you are going too fast".
    exact: bool = False  # Every word has to be explained.


def _frames(*rows: tuple) -> tuple[_Frame, ...]:
    frames = []
    for command, screens, *wordings in rows:
        reason, exact = command.endswith("?"), command.endswith("!")
        for ideas in wordings:
            frames.append(_Frame(command.rstrip("?!"), frozenset(ideas.split()), tuple(screens.split()), reason, exact))
    return tuple(frames)


# "command?" may also come from a reason alone, and "command!" needs every word explained.
FRAMES = _frames(
    ("OPEN_DASHBOARD", "", "HOME", "OPEN HOME", "BACK HOME", "SHOW HOME", "STOP HOME", "BACK HOME PAGE"),
    ("SHOW_PROGRESS", "", "PROGRESS", "SHOW PROGRESS", "OPEN PROGRESS", "PROGRESS QUIZ", "SHOW PROGRESS QUIZ", "PROGRESS PAGE", "PROGRESS SUBJECT", "SHOW PROGRESS SUBJECT"),
    ("OPEN_QUIZ", "home lesson progress marked", "OPEN QUIZ", "STUDY QUIZ", "OPEN QUIZ SUBJECT", "QUIZ SUBJECT", "SHOW QUIZ", "NEXT QUIZ", "CONTINUE QUIZ", "OPEN QUIZ TOPIC", "TEST_ME", "TEST_ME QUIZ", "TEST_ME SUBJECT", "TEST_ME QUIZ SUBJECT", "OPEN TEST_ME"),
    ("OPEN_QUIZ", "quiz", "OPEN QUIZ SUBJECT", "QUIZ SUBJECT"),
    ("RESUME", "home progress quiz failed quiet", "WHERE_I_WAS CONTINUE", "WHERE_I_WAS OPEN", "WHERE_I_WAS BACK", "WHERE_I_WAS LESSON", "WHERE_I_WAS STUDY", "WHERE_I_WAS OPEN LESSON", "WHERE_I_WAS BACK LESSON",
     "WHERE_I_WAS SHOW", "WHERE_I_WAS CONTINUE LESSON"),
    ("RESUME", "home progress quiz failed", "CONTINUE LESSON", "BACK LESSON", "CONTINUE STUDY", "BACK STUDY", "OPEN LESSON", "BACK CHAPTER"),
    ("OPEN_SUBJECT", "", "OPEN SUBJECT", "STUDY SUBJECT", "SHOW SUBJECT", "SUBJECT LESSON", "OPEN SUBJECT LESSON", "STUDY SUBJECT LESSON", "SUBJECT PAGE", "BACK SUBJECT", "CONTINUE SUBJECT", "OPEN STUDY SUBJECT", "CHOOSE SUBJECT", "SUBJECT ONE", "CHOOSE SUBJECT ONE", "OPEN SUBJECT ONE"),
    # In a quiz, "the turtle one" is an answer, so there a chapter has to be called a chapter.
    ("OPEN_CHAPTER", "home lesson progress failed", "TITLE", "TITLE TOPIC", "TOPIC ONE", "CHOOSE TOPIC", "CHOOSE TOPIC ONE", "SHOW TOPIC", "SHOW TOPIC ONE", "OPEN TOPIC ONE", "SUBJECT TOPIC ONE", "OPEN TOPIC"),
    ("OPEN_CHAPTER", "", "NUMBERED", "OPEN NUMBERED", "STUDY NUMBERED", "SHOW NUMBERED", "SUBJECT NUMBERED", "OPEN SUBJECT NUMBERED", "STUDY SUBJECT NUMBERED", "OPEN STUDY NUMBERED",
     "OPEN STUDY SUBJECT NUMBERED", "STUDY TOPIC", "TOPIC CHAPTER", "TOPIC LESSON", "OPEN TOPIC CHAPTER", "OPEN TOPIC LESSON", "STUDY TOPIC LESSON", "STUDY TOPIC CHAPTER",
     "SHOW TOPIC CHAPTER", "SHOW TOPIC LESSON", "OPEN SUBJECT TOPIC", "STUDY SUBJECT TOPIC", "SUBJECT TOPIC", "OPEN STUDY TOPIC", "OPEN SUBJECT TOPIC CHAPTER", "OPEN SUBJECT TOPIC LESSON", "SUBJECT TOPIC CHAPTER", "SUBJECT TOPIC LESSON"),
    ("SHOW_CHAPTERS", "", "CHAPTERS SHOW", "CHAPTERS OPEN", "CHAPTERS SHOW OPEN", "CHAPTERS SUBJECT", "CHAPTERS SHOW SUBJECT", "CHAPTERS OPEN SUBJECT", "CHAPTERS READ SUBJECT", "CHAPTERS READ", "CHAPTERS ASKING", "CHAPTERS ASKING SUBJECT"),
    ("NEXT_CHAPTER", "lesson", "NEXT CHAPTER", "OPEN NEXT CHAPTER", "CONTINUE NEXT CHAPTER", "STUDY NEXT CHAPTER", "SHOW NEXT CHAPTER"),
    ("PREV_CHAPTER", "lesson", "PREVIOUS CHAPTER", "OPEN PREVIOUS CHAPTER", "BACK PREVIOUS CHAPTER", "BACK CHAPTER", "SHOW PREVIOUS CHAPTER"),
    ("NEXT_CONCEPT", "lesson", "NEXT IDEA", "OPEN NEXT IDEA", "NEXT LESSON", "OPEN NEXT LESSON", "STUDY NEXT LESSON", "STUDY NEXT IDEA", "SHOW NEXT IDEA", "CONTINUE NEXT LESSON", "CONTINUE NEXT IDEA"),
    ("PREV_CONCEPT", "lesson", "PREVIOUS IDEA", "OPEN PREVIOUS IDEA", "PREVIOUS LESSON", "OPEN PREVIOUS LESSON", "BACK PREVIOUS LESSON", "BACK PREVIOUS IDEA"),
    ("GO_BACK", "", "OPEN BEFORE_HERE", "BACK BEFORE_HERE", "BACK PAGE", "PREVIOUS PAGE", "OPEN PREVIOUS PAGE", "BACK PREVIOUS PAGE", "OPEN BACK PAGE", "SHOW PREVIOUS PAGE", "LAST PAGE", "OPEN LAST PAGE"),
    ("TRY_AGAIN?", "failed", "NOT_LOADED", "NOT_LOADED LESSON", "NOT_LOADED PAGE", "NOT_LOADED CHAPTER"),
    ("TRY_AGAIN", "failed", "RELOAD", "OPEN AGAIN", "RELOAD PAGE", "RELOAD LESSON", "OPEN AGAIN LESSON", "OPEN AGAIN PAGE", "RELOAD AGAIN", "SHOW AGAIN", "OPEN CHAPTER AGAIN", "RELOAD OPEN", "RELOAD LESSON AGAIN", "RELOAD PAGE AGAIN"),
    # Moving the page
    ("SCROLL_DOWN?", "", "CUT_OFF", "CUT_OFF DOWN", "CUT_OFF PAGE", "CUT_OFF DOWN PAGE", "CUT_OFF SHOW", "CUT_OFF OPTIONS", "CUT_OFF PROGRESS", "CUT_OFF NUMBERED", "CUT_OFF CHAPTERS"),
    ("SCROLL_DOWN", "", "SCROLL DOWN", "DOWN PAGE", "OPEN DOWN", "SCROLL DOWN PAGE", "SHOW DOWN", "OPEN DOWN PAGE", "SHOW DOWN PAGE"),
    ("SCROLL_DOWN_LITTLE", "", "SCROLL DOWN LITTLE", "DOWN PAGE LITTLE", "OPEN DOWN LITTLE", "SCROLL DOWN PAGE LITTLE", "DOWN LITTLE"),
    ("SCROLL_UP", "", "SCROLL UP", "UP PAGE", "OPEN UP", "SCROLL UP PAGE", "SHOW UP", "OPEN UP PAGE", "BACK UP", "SCROLL BACK UP", "SHOW UP PAGE"),
    ("SCROLL_UP_LITTLE", "", "SCROLL UP LITTLE", "UP PAGE LITTLE", "OPEN UP LITTLE", "SCROLL UP PAGE LITTLE", "UP LITTLE", "BACK UP LITTLE"),
    ("SCROLL_BOTTOM", "", "OPEN BOTTOM", "SCROLL BOTTOM", "SHOW BOTTOM", "SCROLL DOWN BOTTOM", "OPEN DOWN BOTTOM", "SCROLL PAGE BOTTOM"),
    ("SCROLL_TOP", "", "OPEN TOP", "SCROLL TOP", "SHOW TOP", "BACK TOP", "SHOW FROM_START", "SCROLL FROM_START", "SCROLL UP TOP", "OPEN UP TOP", "OPEN BACK TOP", "SCROLL PAGE TOP"),
    ("SHOW_NEXT_PARAGRAPH", "quiet", "SHOW NEXT PARAGRAPH", "OPEN NEXT PARAGRAPH", "NEXT PARAGRAPH", "SCROLL NEXT PARAGRAPH"),
    ("NEXT_SECTION", "lesson", "NEXT SECTION", "SHOW NEXT SECTION", "OPEN NEXT SECTION", "SCROLL NEXT SECTION"),
    ("SHOW_PREVIOUS_SECTION", "lesson", "PREVIOUS SECTION", "SHOW PREVIOUS SECTION", "OPEN PREVIOUS SECTION", "BACK PREVIOUS SECTION", "BACK SECTION"),
    # Reading aloud
    ("READ_LESSON", "quiet", "READ", "READ ONE", "READ LESSON", "READ PAGE", "READ CHAPTER", "OPEN READ", "READ LESSON OPEN", "READ IDEA", "READ LESSON FROM_START", "READ PAGE FROM_START", "READ LESSON FROM_START PAGE",
     "READ OPEN LESSON", "READ IT"),
    ("READ_FROM_START", "lesson", "READ FROM_START", "OPEN FROM_START", "FROM_START", "READ OPEN FROM_START", "READ AGAIN FROM_START", "OPEN AGAIN FROM_START", "READ OPEN AGAIN FROM_START", "FROM_START AGAIN", "READ LESSON AGAIN", "OPEN LESSON AGAIN", "LESSON FROM_START", "OPEN LESSON FROM_START",
     "READ LESSON AGAIN FROM_START", "READ LESSON FROM_START"),
    ("READ_VISIBLE", "", "READ HERE", "READ HERE ONLY", "READ HERE OPEN", "READ HERE SHOW"),
    ("PAUSE_READING", "reading", "WAIT", "STOP READ WAIT", "STOP WAIT", "STOP READ", "WAIT READ", "STOP LESSON", "WAIT LESSON", "STOP", "STOP PARAGRAPH WAIT"),
    ("PAUSE_READING?", "reading", "AWAY", "AWAY WAIT"),
    ("RESUME_READING", "paused reading", "CONTINUE", "CONTINUE READ", "CONTINUE LESSON", "READ WHERE_I_WAS", "CONTINUE READ WHERE_I_WAS", "CONTINUE WHERE_I_WAS", "OPEN READ AGAIN", "OPEN WHERE_I_WAS", "OPEN READ WHERE_I_WAS",
     "CONTINUE READ LESSON", "OPEN AGAIN WHERE_I_WAS", "OPEN READ AGAIN WHERE_I_WAS", "OPEN AGAIN", "READ LESSON WHERE_I_WAS", "BACK WHERE_I_WAS"),
    ("REPEAT_POINT", "reading paused", "AGAIN", "READ AGAIN", "AGAIN PARAGRAPH", "READ AGAIN PARAGRAPH", "READ PARAGRAPH", "BACK PARAGRAPH", "NOT_CLEAR AGAIN", "STUDY NOT_CLEAR", "STUDY NOT_CLEAR PARAGRAPH", "READ AGAIN LAST", "AGAIN LAST PARAGRAPH", "READ AGAIN LAST PARAGRAPH", "READ LAST PARAGRAPH", "OPEN AGAIN PARAGRAPH"),
    ("REPEAT_POINT?", "reading", "NOT_CLEAR", "NOT_CLEAR PARAGRAPH"),
    ("REPEAT_SENTENCE", "reading paused", "AGAIN SENTENCE", "READ AGAIN SENTENCE", "READ PREVIOUS SENTENCE", "READ AGAIN PREVIOUS SENTENCE", "PREVIOUS SENTENCE", "BACK SENTENCE", "AGAIN PREVIOUS SENTENCE", "READ LAST SENTENCE", "LAST SENTENCE", "AGAIN LAST SENTENCE", "READ AGAIN LAST SENTENCE"),
    ("REPEAT_SENTENCE?", "reading", "NOT_CLEAR SENTENCE", "NOT_CLEAR PREVIOUS SENTENCE", "NOT_CLEAR LAST SENTENCE"),
    ("READ_PREVIOUS_PARAGRAPH", "reading paused", "READ PREVIOUS PARAGRAPH", "READ AGAIN PREVIOUS PARAGRAPH", "AGAIN PREVIOUS PARAGRAPH", "READ PREVIOUS", "READ AGAIN PREVIOUS", "OPEN PREVIOUS PARAGRAPH", "PREVIOUS PARAGRAPH", "BACK PREVIOUS PARAGRAPH"),
    ("SKIP_PARAGRAPH", "reading paused", "SKIP", "SKIP PARAGRAPH", "NEXT PARAGRAPH", "OPEN NEXT PARAGRAPH", "READ NEXT PARAGRAPH", "SKIP NEXT PARAGRAPH", "CONTINUE NEXT PARAGRAPH", "KNOWN SKIP PARAGRAPH", "KNOWN SKIP", "OPEN NEXT", "CONTINUE NEXT", "READ NEXT", "SKIP READ PARAGRAPH", "KNOWN NEXT PARAGRAPH"),
    ("SPEAK_SLOWER?", "", "SLOW", "READ SLOW", "SLOW LITTLE", "READ SLOW LITTLE", "OPEN SLOW"),
    ("SPEAK_FASTER?", "", "FAST", "READ FAST", "FAST LITTLE", "READ FAST LITTLE", "OPEN FAST"),
    ("SPEAK_NORMAL", "", "NORMAL READ", "NORMAL", "NORMAL OPEN", "NORMAL BACK"),
    ("EXPLAIN_AGAIN", "lesson marked", "EXPLAIN AGAIN", "EXPLAIN", "EXPLAIN PARAGRAPH", "EXPLAIN AGAIN PARAGRAPH", "EXPLAIN SLOW", "EXPLAIN IDEA", "EXPLAIN NOT_CLEAR", "EXPLAIN READ", "EXPLAIN LESSON"),
    # The quiz
    ("HINT", "quiz", "HINT", "OPEN HINT", "SHOW HINT", "READ HINT", "HINT ANSWER", "OPEN HINT ANSWER", "OPEN HINT QUESTION", "HINT QUESTION"),
    ("READ_QUESTION", "quiz", "READ QUESTION", "AGAIN QUESTION", "READ AGAIN QUESTION", "READ QUESTION OPTIONS", "READ AGAIN QUESTION OPTIONS", "AGAIN QUESTION OPTIONS", "READ AGAIN", "AGAIN", "READ", "READ HERE QUESTION"),
    ("READ_QUESTION", "quiz", "ASKING QUESTION"),
    ("READ_QUESTION?", "open", "NOT_CLEAR", "NOT_CLEAR QUESTION", "NOT_CLEAR QUESTION OPTIONS"),
    ("READ_OPTIONS", "quiz", "READ OPTION", "READ OPTIONS", "AGAIN OPTIONS", "READ AGAIN OPTIONS", "ASKING OPTIONS"),
    ("READ_OPTIONS?", "open", "NOT_CLEAR OPTIONS"),
    ("READ_ONE", "quiz", "READ WHICH", "AGAIN WHICH", "READ AGAIN WHICH", "READ OPTION WHICH", "READ AGAIN OPTION WHICH", "AGAIN OPTION WHICH", "ASKING OPTION WHICH"),
    ("READ_ONE?", "open", "NOT_CLEAR WHICH", "NOT_CLEAR OPTION WHICH"),
    ("SHOW_QUESTION", "quiz", "SHOW QUESTION", "OPEN QUESTION", "SCROLL QUESTION", "SHOW QUESTION PAGE", "SCROLL UP QUESTION", "BACK QUESTION"),
    ("SHOW_OPTIONS", "quiz", "SHOW OPTIONS", "SCROLL OPTIONS", "SCROLL DOWN OPTIONS", "OPEN OPTIONS"),
    ("SHOW_SUBMIT", "quiz", "SHOW SUBMIT_BUTTON", "SCROLL SUBMIT_BUTTON", "OPEN SUBMIT_BUTTON", "ASKING SUBMIT_BUTTON"),
    ("SHOW_ANSWER", "quiz", "SHOW ANSWER", "ASKING ANSWER"),
    ("SHOW_ANSWER?", "open", "FORGOT ANSWER"),
    ("SHOW_EXPLANATION", "marked", "WHY", "SHOW WHY", "READ WHY", "OPEN WHY", "READ WHY ANSWER", "SHOW WHY ANSWER", "ASKING WHY", "WHY EXPLAIN"),
    ("NEXT_QUESTION", "quiz", "NEXT QUESTION", "OPEN NEXT QUESTION", "SHOW NEXT QUESTION", "CONTINUE NEXT QUESTION", "READ NEXT QUESTION", "NEXT QUIZ", "OPEN NEXT QUIZ"),
    ("NEXT_QUESTION", "marked", "NEXT", "OPEN NEXT", "CONTINUE", "CONTINUE NEXT", "CONTINUE QUIZ", "SHOW NEXT"),
    ("SUBMIT_ANSWER!", "open", "SUBMIT", "SUBMIT FAST", "SUBMIT ANSWER", "CONTINUE SUBMIT", "CONTINUE SUBMIT ANSWER"),
    # The rest
    ("HELP", "", "HELP", "SHOW HELP", "READ HELP"),
    ("STOP_LISTENING!", "", "MIC_OFF"),
    ("LOG_OUT!", "", "SIGN_OUT", "OPEN SIGN_OUT", "KNOWN SIGN_OUT"),
)

# Two of these in one sentence ask for the same thing, so the first is enough.
_ALIKE = (
    {"PAUSE_READING", "STOP_SPEAKING", "RESUME_READING"},
    {"REPEAT_POINT", "SPEAK_SLOWER"},
    {"SKIP_PARAGRAPH", "SHOW_NEXT_PARAGRAPH", "RESUME_READING"},
    {"REPEAT_POINT", "REPEAT_SENTENCE", "EXPLAIN_AGAIN"},
    {"READ_QUESTION", "READ_OPTIONS"},
    {"RESUME", "RESUME_READING", "OPEN_SUBJECT"},
    {"OPEN_CHAPTER", "RESUME"},
    {"READ_LESSON", "READ_FROM_START", "READ_VISIBLE"},
    {"SPEAK_SLOWER", "READ_LESSON", "RESUME_READING"},
    {"SCROLL_DOWN", "SCROLL_DOWN_LITTLE"},
    {"SCROLL_UP", "SCROLL_UP_LITTLE"},
    {"NEXT_QUESTION", "OPEN_QUIZ"},
)
# Ideas that a frame may leave unused. Any other idea that is left over speaks against the frame.
_MAY_BE_LEFT = frozenset({"SHOW", "OPEN", "READ", "ONLY", "PAGE", "LITTLE", "KNOWN", "STUDY", "WAIT", "HERE", "BACK", "CONTINUE", "LESSON", "NOT_CLEAR", "AGAIN", "PARAGRAPH", "CHOOSE", "ANSWER", "ASKING", "QUIZ", "IT", "ONE", "LAST"})


@dataclass
class _Part:
    """One part of the sentence, with the ideas found in it."""

    text: str
    is_reason: bool
    ideas: dict[str, int] = field(default_factory=dict)  # The idea, and where it starts.
    unexplained: list[str] = field(default_factory=list)
    subject: str | None = None
    number: int | None = None
    topic: Topic | None = None
    options: tuple[int, ...] = ()
    refuses: bool = False
    reported: bool = False  # Follows "my teacher said".
    same_clause: bool = True  # Said in one breath with the part before it.
    by_sound: bool = False  # A word was replaced by one that sounds like it.
    long_ideas: set[str] = field(default_factory=set)  # Ideas that four or more words express.
    # The words that name a chapter, a lesson or a question's subject.
    about: list[str] = field(default_factory=list)

    @property
    def is_report(self) -> bool:
        return self.reported or bool(_REPORTING.search(self.text))

    @property
    def is_request(self) -> bool:
        return (
            bool(_REQUESTING.search(self.text) or self.long_ideas & {"HELP", "MIC_OFF", "TEST_ME", "QUESTION"})
            or _begins_with_action(self)
            # "Little bit down move the page".
            or bool(not self.unexplained and self.ideas.keys() & {"SCROLL", "SHOW", "READ"} and not _TELLING.search(self.text))
        )

    @property
    def names_unknown(self) -> bool:
        """"The dinosaurs chapter": a thing is named, and the name is not known here."""
        names = {word for pattern in _NAMED for match in pattern.finditer(self.text) for word in match.groups() if word}
        return bool(names & set(self.unexplained))


# --- Details -------------------------------------------------------------------------------------

_ANY_SUBJECT = "|".join(_SUBJECTS.values()).replace("|social|", "|social(?! science| studies)|")
_CHAPTER_NUMBER = re.compile(
    rf"\b(?:chapter|unit|lesson)(?: number| no)? (?P<after>{_NUMBER})\b|\b(?P<before>{_ORDINAL}|last) (?:(?:{_ANY_SUBJECT}) )?(?:chapter|unit|lesson)\b"
)
_NUMBERED_SUBJECT = re.compile(rf"\b(?P<place>{_ORDINAL}|last) subject\b")
_NUMBERED_ONE = re.compile(rf"\b(?:the |number )?(?P<place>{_ORDINAL}|{_NUMBER}) (?:one|1)\b(?: from (?:the )?top)?(?: (?:in|of|on) (?:the|this) list)?|\bnumber (?P<number>{_NUMBER})\b")


_NAMED = (
    re.compile(r"\b(\w+) (?:chapter|lesson|unit|quiz|page|subject|one|1)\b"),
    re.compile(r"\b(?:chapter|lesson|unit|quiz|page|one|1) (?:about|on|called|named|with|of) (?:the )?(\w+)(?: and (\w+))?"),
)


def _number(word: str) -> int:
    return int(word) if word.isdigit() else _NUMBERS[word]


_ABOUT_LESSON = re.compile(r"\b(?:chapter|lesson|unit|one|1|part) (?:about|on|with|where|that|which|of)\b|\b(?:chapter|lesson|unit)$")


def _find_topic(text: str, topics: Iterable[Topic], subject: str | None) -> tuple[Topic, list[str]] | None:
    """The one chapter whose own words are in the text."""
    words = [word for word in text.split() if len(word) > 2]
    topics = [topic for topic in topics if not subject or topic.subject == subject]

    def named_by(kind: str) -> list[tuple[int, Topic, list[str]]]:
        hits = []
        for topic in topics:
            if found := [word for word in words if stem(word) in getattr(topic, kind)]:
                hits.append((len({stem(word) for word in found}), topic, found))
        return hits

    # The words of a lesson count only next to "lesson about", because many have other uses.
    hits = named_by("words") or (named_by("taught") if _ABOUT_LESSON.search(text) else [])
    if not hits:
        return None
    most = max(count for count, _, _ in hits)
    best = [(topic, found) for count, topic, found in hits if count == most]
    return best[0] if len(best) == 1 else None


def stem(word: str) -> str:
    """"Plants" and "plant", and "measuring" and "measurements", are one word here."""
    for ending in ("ements", "ement", "ments", "ment", "ings", "ing", "ies", "es", "s", "y", "e"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word


_LETTERS = {"a": 0, "ay": 0, "b": 1, "be": 1, "bee": 1, "c": 2, "see": 2, "sea": 2, "si": 2, "d": 3, "dee": 3, "di": 3, "the": 3, "hay": 0, "hey": 0, "eh": 0}
_LETTER = re.compile(r"\b(?:option|letter|choice|answer) (?P<named>a|ay|hay|hey|eh|b|be|bee|c|see|sea|si|d|dee|di)\b|(?<!\w)(?P<bare>[bcd])(?!\w)")
_BARE_A = re.compile(r"\b(?:is|with|for|choose|select|pick|mark|to|want|be) a(?= (?:miss|sir|madam|ma'am|teacher|only|please)\b|$)")
_FROM_END = re.compile(
    rf"\b(?P<place>{_ORDINAL}) (?:1 |one |option )?(?:from|to) (?:the )?(?:last|bottom|end|below)(?: (?:1|one|option))?\b"
    r"|\b(?P<before>(?:the )?(?:1 |one |option )?(?:just )?(?:before|above) (?:the )?last(?: (?:1|one|option))?|last but (?:1|one)|second last(?: (?:1|one|option))?)\b"
)
_PLACE = re.compile(
    rf"\b(?P<place>{_ORDINAL}|last|final|top|bottom|topmost|bottommost) (?:1|one|option|choice|answer)\b|\b(?:number|option|choice) (?P<number>{_NUMBER})\b"
    rf"|(?<=want the )(?P<wanted>{_ORDINAL}|last)$|(?<=choose the )(?P<chosen>{_ORDINAL}|last)$|(?<=take the )(?P<taken>{_ORDINAL}|last)$"
)


def _find_options(text: str, choices: tuple[str, ...], question: str) -> tuple[list[int], list[str]]:
    """The options that are named by letter, place or words, and the words that name them."""
    count = len(choices)
    if not count:
        return [], []
    found: list[int] = []
    used: list[str] = []

    def take(match: re.Match[str], index: int) -> str:
        if 0 <= index < count:
            found.append(index)
            used.extend(match[0].split())
        return " , "

    rest = _FROM_END.sub(lambda m: take(m, count - _number(m["place"]) if m["place"] else count - 2), text)

    def by_place(match: re.Match[str]) -> str:
        word = match["place"] or match["number"] or match["wanted"] or match["chosen"] or match["taken"]
        if word in ("last", "final", "bottom", "bottommost"):
            return take(match, count - 1)
        return take(match, 0 if word in ("top", "topmost") else _number(word) - 1)

    rest = _PLACE.sub(by_place, rest)
    rest = _LETTER.sub(lambda m: take(m, _LETTERS[m["named"] or m["bare"]]), rest)
    if match := _BARE_A.search(rest):
        take(match, 0)

    # "Oh live read lee" is one option, misheard as a whole.
    if not found and len(text.split()) <= 6:
        heard = _sound(text.replace(" ", ""))
        alike = [index for index, choice in enumerate(choices) if len(heard) >= 4 and _sound(normalise(choice).replace(" ", "")) == heard]
        if len(alike) == 1:
            return alike, text.split()

    # The words that only one option has. A word of the question itself names no option.
    own = [set(normalise(choice).split()) for choice in choices]
    asked = set(normalise(question).split())
    for index, words in enumerate(own):
        others = set().union(*(other for at, other in enumerate(own) if at != index))
        distinct = {word for word in words - others if len(word) > 2 and word not in _PLAIN and word not in asked}
        spoken = rest.split()
        pairs = [(spoken[at] + spoken[at + 1], [spoken[at], spoken[at + 1]]) for at in range(len(spoken) - 1)]
        hits = [word for word in spoken if word in distinct]
        for joined, two in pairs:
            if any(SequenceMatcher(None, joined, word).ratio() >= 0.9 for word in distinct if len(word) > 6):
                hits.extend(two)
        if hits:
            found.append(index)
            used.extend(hits)
            used.extend(word for word in words if word in spoken)
    return list(dict.fromkeys(found)), used


# --- Reading one part ----------------------------------------------------------------------------


def _read_part(text: str, is_reason: bool, scene: Scene) -> _Part:
    part = _Part(text, is_reason)
    explained: set[int] = set()
    words = text.split()
    starts = [0]
    for word in words:
        starts.append(starts[-1] + len(word) + 1)

    def explain(start: int, end: int) -> None:
        explained.update(at for at in range(len(words)) if start <= starts[at] < end)

    for subject, names in _SUBJECTS.items():
        if named := [*re.finditer(rf"\b(?:{names})\b", text)]:
            part.subject = subject
            part.ideas["SUBJECT"] = named[0].start()
            for match in named:
                explain(*match.span())
            break

    if (match := _NUMBERED_SUBJECT.search(text)) and not part.subject:
        subjects = list(dict.fromkeys(topic.subject for topic in scene.topics))
        place = len(subjects) if match["place"] == "last" else _number(match["place"])
        if place <= len(subjects):
            part.subject = subjects[place - 1]
            part.ideas["SUBJECT"] = part.ideas["ONE"] = match.start()
            explain(*match.span())
    if match := _CHAPTER_NUMBER.search(text):
        word = match["after"] or match["before"]
        if word != "last":
            part.number = _number(word)
            part.ideas["NUMBERED"] = match.start()
            explain(*match.span())
    elif scene.screen == "home" and (match := _NUMBERED_ONE.search(text)):
        part.number = _number(match["place"] or match["number"])
        part.ideas["NUMBERED"] = match.start()
        explain(*match.span())

    if scene.screen == "quiz" and scene.choices:
        options, used = _find_options(text, scene.choices, scene.question)
        part.options = tuple(options)
        if options and used == words:
            part.ideas["WHICH"] = 0
            return part
        if options:
            part.ideas["WHICH"] = 0
            explained.update(at for at, word in enumerate(words) if word in used)

    # The longest wording wins at each place, so "test myself" is not also "myself".
    taken: list[tuple[int, int]] = []
    matches = [
        (match.end() - match.start(), match.start(), match.end(), name)
        for name, pattern in _IDEA_PATTERNS.items()
        for match in pattern.finditer(text)
        if match.end() > match.start()
    ]
    for _, start, end, name in sorted(matches, key=lambda one: (-one[0], one[1])):
        inside = any(start < other_end and end > other_start for other_start, other_end in taken)
        # Two ideas may share the same words: "give" can open something, and also send an answer.
        same = (start, end) in taken
        if inside and not same:
            continue
        taken.append((start, end))
        part.ideas.setdefault(name, start)
        if text[start:end].count(" ") >= 3 and name != "NOT_CLEAR":
            part.long_ideas.add(name)
        explain(start, end)

    # "I did not understand" and "not so fast" are ideas of their own, and refuse nothing.
    refusals = [
        match for match in _REFUSING.finditer(text)
        # The "do" of "do not retry" can also mean "start", so only a refusal inside an idea is left out.
        if not any(start <= match.start() and match.end() <= end for start, end in taken)
        # "I don't know what is asked, tell me" asks for something.
        and not re.match(r"(?:don't|do not|didn't|cannot|can't) (?:know|remember|see)\b", text[match.start() :])
    ]
    # "You need not go this slow" asks for more speed.
    for speed, opposite in (("SLOW", "FAST"), ("FAST", "SLOW")):
        if speed in part.ideas and any(match.start() < part.ideas[speed] for match in refusals):
            part.ideas[opposite] = part.ideas.pop(speed)
            refusals = []
            break
    part.refuses = bool(refusals)

    if part.number is None:
        if found := _find_topic(text, scene.topics, part.subject):
            part.topic, topic_words = found
            if part.topic.title in text:
                part.ideas["TITLE"] = text.index(part.topic.title)
                topic_words = part.topic.title.split()
            part.ideas["TOPIC"] = text.index(topic_words[0])
            part.about = topic_words
            explained.update(at for at, word in enumerate(words) if word in topic_words)
    if _ASKING.match(text):
        part.ideas["ASKING"] = 0
    part.unexplained = [word for at, word in enumerate(words) if at not in explained and word not in _PLAIN]
    return part


# --- Cutting the sentence ------------------------------------------------------------------------

# "After thinking about it, I feel the answer is B": the request starts in the middle.
_NEW_START = re.compile(
    r"(?<=\w) (?=(?:(?:can|could|will|would|may|shall) (?:you|i|we)|(?:please|kindly) [\w']+ \w+|let(?:'s| us| me)|you can|better (?:you|we)"
    r"|i (?:(?:only|really|just|also) )*(?:feel|think|believe|guess|want|need|have|must|would|will|am|choose|pick|can|can't|cannot|could|couldn't|don't|do not|did|didn't|was|already|never)|i'd|i'll|i'm|i've"
    r"|my (?:final|real|new|correct) answer|(?:give|show|tell|take|bring|ask|let|put) (?:me|us)|(?:take|remove) my|what (?:is|are|was|does|did|happened)|where (?:is|are|did)|how (?:do|did|can|is)|why (?:is|did|does|was)"
    r"|(?:put|make|change|turn|bring|keep|say|play|read|tell|do) (?:it|that|them)|open|read|repeat|skip|scroll|pause|resume|submit|explain|keep (?:going|reading)|continue|stop|start|go (?:to|back|ahead|on))\b)"
)
# After one of these a verb belongs to the same request: "I want you to read this".
_GOVERNS = frozenset(
    """to you can could will would shall should may might must please kindly and or not don't dont never just only also then now i we they he she it who that which
    me us let lets let's a an the my your this no any if when how what where why before after without of for by better again say saying
    said word words command button first last next full always even still didn't doesn't can't cannot won't is are was be ok okay yes so but about did do does until till""".split()
)
# "Without telling the answer" limits a request, and does not refuse it.
_LIMITING = re.compile(r"\bwithout \w+ing\b.*$")
# "It is better if we start again" is a polite "please start again".
_POLITE_IF = re.compile(
    r"\b(?:(?:it|that) (?:is|would be|will be)|it's|would be) (?:\w+ )?(?:better|good|nice|great|helpful) if (?:you|we|i)(?: can| could)?\b"
    r"|\b(?:would|do) you mind(?: if you)?\b"
)
# "The next part of the lesson" is a part. The lesson only says where it is.
_PLACE_OF_PART = re.compile(r"\b(part|portion|section|paragraph|para|point|line|sentence|heading|bit) (?:of|in|from) (?:the|this) (?:lesson|page|chapter|story)\b")

# A "no" in the middle takes back what came before it. "There is no next question" does not.
_NO = re.compile(r"(?:^| )(?:(?:or|but|oh|and) )?(?:no|nope)(?: no| nope)*(?: wait| sorry)?(?= |$)")
_NOT_TAKING_BACK = re.compile(r"\b(?:otherwise|else|is|are|was|there's|have|has|had|with|say|said|saying|means?|in|got|makes?|see)$")
_NO_SUCH_THING = re.compile(r" (?:more|need|idea|one|problem|other|doubt|matter|use|hints?|clues?|help|quiz|sound|reading|time|thanks)\b")
_LEFT_OVER_NO = re.compile(r"^(?:(?:not (?:now|yet|that|this|it)|never mind(?! the\b| about\b)|forget (?:it|that)|leave (?:it|that)|sorry|wait|actually|i mean|i meant) )+(?=\w+ \w)")

_VERBS = "open|go|take|show|tell|read|say|repeat|choose|pick|select|mark|start|begin|continue|skip|submit|give|bring|move|scroll|pause|explain|put|play|resume|stop"
_NEXT_REQUEST = rf"(?:(?:just|only|instead|but|please|now|rather|you) )*(?:{_VERBS}|i want|i need|i would|i'd|can you|could you)"
# "Don't choose C, choose D". The refused part is a whole request of its own, so "don't let it go
# home" and "I don't want to go home" stay refusals.
_REFUSED_REQUEST = re.compile(
    rf"(?:^|(?<= ))(?:please )?(?:do not|don't|dont|never) (?:(?:skip|stop|submit|choose|pause|read|close)|(?:{_VERBS}|try|close|change)(?: (?!to\b)\w+){{1,5}}?)"
    rf"(?<! to)(?<! me)(?<! and)(?<! or)(?<! the)(?<! a)(?<! you)(?<! my) (?={_NEXT_REQUEST}\b)"
)
# "Not maths, the science one", "the second last, not the second".
_DETAIL = rf"(?:(?:{_ANY_SUBJECT})|(?:{_ORDINAL}|last)(?: (?:one|1|chapter|option))?|(?:chapter |option |number )?(?:{_NUMBER}|[a-d]))"
_NOT_THIS_BUT = re.compile(rf"^(?:.*? )?not (?:the |to )?{_DETAIL} (?=.*{_DETAIL}\b)")
_ONLY_NOT_THIS = re.compile(rf"^(?:and |but )?not (?:the |to )?{_DETAIL}$")
# "The Indus city lesson, not the history one": what follows "not" only says which one is not meant.
_CONTRASTS = re.compile(rf"\b(?:one|1|chapter|lesson|unit|subject|{_ANY_SUBJECT})(?P<other> not (?:the |about |that |to )?(?!(?:now|yet|sure|clear|there|here|ready|at|so|\w+(?:ing|ed))\b)[\w' ]+)$")
_BUT_NOT_THIS = re.compile(rf"(?<=\w)(?: and| but)? not (?:the |to )?{_DETAIL}$")


@dataclass(frozen=True)
class _Said:
    """What is left of a sentence once everything that was taken back is gone."""

    text: str
    earlier: str = ""  # What was taken back or refused.


def _final_wish(text: str) -> _Said:
    """The last thing asked for. "Open English, no, science" ends in "science"."""
    # "Wait for me" asks for a pause. A bare "wait" takes something back.
    # "No option B", without a comma, may refuse B. "No, option B" chooses it.
    text = re.sub(r"\bno (?=(?:option|choice|answer) [a-d]\b)", "not ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b[Ww]ait(?= (?:for|till|until|some|a|there|here)\b)", "pause", text)
    said = [clause for clause in clauses_of(text) if clause.text]
    last = max((at for at, clause in enumerate(said) if clause.corrects), default=0)
    earlier = " ".join(clause.text for clause in said[:last])
    if said and said[0].corrects and last == 0 and _NO_SUCH_THING.match(f" {said[0].text}"):
        # "No hints, I want to do it alone".
        return _Said(" , ".join([f"not any {said[0].text}", *(clause.text for clause in said[1:])]))
    kept: list[str] = []
    for clause in said[last:]:
        words = clause.text
        for no in reversed([*_NO.finditer(words)]):
            before, after = words[: no.start()], words[no.end() :]
            if before and after and not _NOT_TAKING_BACK.search(before) and not _NO_SUCH_THING.match(after):
                earlier, words, kept = f"{earlier} {' '.join(kept)} {before}", after.strip(), []
                break
        while refused := _REFUSED_REQUEST.search(words):
            earlier = f"{earlier} {words[: refused.end()]}"
            words = words[refused.end() :]
        if other := _NOT_THIS_BUT.search(words):
            earlier, words = f"{earlier} {words[: other.end()]}", words[other.end() :]
        if undone := _LEFT_OVER_NO.match(words):
            earlier, words = f"{earlier} {undone[0]}", words[undone.end() :]
        if _ONLY_NOT_THIS.match(words) and len(said) > 1:
            earlier = f"{earlier} {words}"
            continue
        if other := _CONTRASTS.search(words):
            earlier, words = f"{earlier} {other['other']}", words[: other.start("other")]
        if other := _BUT_NOT_THIS.search(words):
            earlier, words = f"{earlier} {other[0]}", words[: other.start()]
        kept.append(words.strip())
    return _Said(" , ".join(kept), earlier.strip())


# "We have a science quiz on Friday" says how things are.
_STATING = re.compile(r"^(?:we|he|she|they|there|my|our|his|her) (?:\w+ )?(?:have|has|had|is|was|are|were|got|gets)\b")


def _same_request(before: list[str], after: str) -> bool:
    """Whether the words belong to the request before them, although a new one could start here."""
    if after.startswith(("i ", "i'")):
        return bool({"how", "what", "where", "which", "why", "when", "whether", "if", "that"} & {*before[-6:]}) and not _NEW_WISH.match(after)
    verb = after.split()[0]
    if not before:
        return True
    if verb in ("what", "where", "how", "why"):
        return before[-1] in _GOVERNS or before[-1] in _ABOUT_KNOWING
    if verb in _VERB_STARTS and before[-1] in _GOVERNS and not (before[-1] in ("me", "it") and before[-2:-1] != ["let"] and len(before) > 3):
        return True
    # "Science second chapter open pannu": the verb comes last.
    verb, *rest = after.split()
    return verb in ("open", "read", "repeat", "explain", "start", "submit", "skip") and all(
        word in _PLAIN and word not in ("it", "this", "that", "again", "from") for word in rest
    )


_ABOUT_KNOWING = frozenset("know see hear understand explain forgot forget remember check find out learn ask asked asking wonder wondering wanted sure like".split())
_VERB_STARTS = frozenset("open read repeat skip scroll pause resume submit explain keep continue stop start go give show tell take bring ask put make change turn say play do".split())
_NEW_WISH = re.compile(r"i(?:'d|'ll| (?:want|need|think|feel|guess|choose|pick|will|would|am ready))\b")


def _pieces(clause: str) -> Iterable[tuple[str, bool]]:
    """The parts of one clause, and whether each is only a reason."""
    at, join, depends, asked = 0, "", False, False
    for match in [*_JOINS.finditer(clause), None]:
        piece = clause[at : match.start() if match else len(clause)].strip()
        # "Try again, and if it doesn't come then go home" asks for the first thing now.
        depends = depends and join == "then" or join == "if" and at > 0 and match is not None and asked
        reason = bool(re.fullmatch(_REASON_JOINS, join) or _STATING.match(piece) or depends)
        asked = asked or not reason and bool(piece)
        begun = 0
        for start in _NEW_START.finditer(piece):
            if _same_request(piece[begun : start.start()].split(), piece[start.end() :]):
                continue
            # "Can you please open" is one start, and "I think I want" as well.
            if len(piece[begun : start.start()].split()) >= (2 if reason else 3):
                yield piece[begun : start.start()].strip(), reason
                begun, reason = start.end(), False
        if piece[begun:].strip():
            yield piece[begun:].strip(), reason
        if match:
            at, join = match.end(), match["join"]


_HEARD_FOR = ("pause", "quiz", "option", "chapter", "science", "maths", "paragraph", "lesson", "progress", "question", "continue", "repeat", "scroll", "explain")


def _sound(word: str) -> str:
    """The consonants of a word as they sound: "queese" and "quiz" are both "ks"."""
    for spelling, sound in (("qu", "k"), ("ck", "k"), ("ph", "f"), ("tion", "shn"), ("ce", "se"), ("ci", "si"), ("c", "k"), ("q", "k"), ("z", "s")):
        word = word.replace(spelling, sound)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouwhy]", "", word))


_SOUNDS = {_sound(word): word for word in _HEARD_FOR}


def _by_sound(part: _Part, scene: Scene) -> _Part:
    """The part with misheard words put right, but only when it then makes complete sense."""
    fixed = {word: _SOUNDS[_sound(word)] for word in part.unexplained if _sound(word) in _SOUNDS}
    # "My friend chose B" is clear as it is, although "chose" sounds a little like "quiz".
    if not fixed or part.is_report:
        return part
    better = _read_part(" ".join(fixed.get(word, word) for word in part.text.split()), part.is_reason, scene)
    better.by_sound = True
    return part if better.unexplained else better


# What a request can point at with "that one", "there" or "it".
_THINGS = frozenset({"TOPIC", "TITLE", "NUMBERED", "SUBJECT", "CHAPTER", "CHAPTERS", "LESSON", "PARAGRAPH", "SENTENCE", "PREVIOUS", "NEXT", "WHERE_I_WAS", "QUIZ", "PROGRESS", "HOME", "QUESTION", "OPTIONS", "WHICH", "NOT_CLEAR"})
_POINTING = re.compile(r"\b(?:it|that|there|those|them|this|one|1|same)\b")


def _parts(said: _Said, scene: Scene) -> list[_Part]:
    """The parts of what the learner finally asked for."""
    parts: list[_Part] = []
    for clause in said.text.split(" , "):
        for wrong, right in (*_REWORDED, *_MISHEARD):
            clause = wrong.sub(right, clause)
        clause = _POLITE_IF.sub("please", _PLACE_OF_PART.sub(r"\1", _LIMITING.sub("", clause)))
        # "Ratio and proportion" is one chapter, and "the question and the options" one thing.
        clause = re.sub(r"\bquestions? (?:and|with|along with) (?:all )?(?:the |its )?(?=options|choices|answers)", "question ", clause)
        for topic in scene.topics:
            if " and " in topic.title:
                clause = clause.replace(topic.title, topic.title.replace(" and ", " "))
        new = [_by_sound(_read_part(piece, reason, scene), scene) for piece, reason in _pieces(clause) if piece]
        if new:
            new[0].same_clause = False
        parts.extend(new)
    for part, following in zip(parts, parts[1:], strict=False):
        following.reported = bool(_SAYING.search(part.text)) and part.is_report
    if not (said.earlier and parts):
        return parts
    before = _read_part(said.earlier, False, scene)
    final = parts[-1]
    # "Science chapter 1, I mean chapter 4": the subject was not taken back.
    if before.subject and final.number is not None and not any(part.subject for part in parts):
        final.subject = before.subject
        final.ideas["SUBJECT"] = 0
    # "Tell me the options, no, only the second one": still to be read, and not chosen.
    # "This chapter is over, put the next one".
    if final.ideas.keys() & {"NEXT", "PREVIOUS"} and _POINTING.search(final.text):
        final.ideas.update({idea: 0 for idea in ("CHAPTER", "IDEA", "QUESTION", "PARAGRAPH") if idea in before.ideas})
    if final.options and "READ" in before.ideas and not {"CHOOSE", "READ"} & final.ideas.keys():
        final.ideas["READ"] = 0
    return parts


def _with_reference(part: _Part, parts: list[_Part]) -> _Part | None:
    """The part, with "that" and "there" replaced by what the rest of the sentence names."""
    points = bool(_POINTING.search(part.text))
    if not points and not part.ideas.keys() <= {"OPEN", "STUDY", "SHOW", "CHAPTER", "LESSON"}:
        return None
    at = next(index for index, other in enumerate(parts) if other is part)
    others = [other for other in [*reversed(parts[:at]), *parts[at + 1 :]] if _THINGS & other.ideas.keys() and not other.refuses and (points or not other.is_report and not other.unexplained)]
    if not others:
        return None
    named = others[0]
    return replace(
        part,
        ideas={**{idea: 0 for idea in named.ideas if idea in _THINGS}, **part.ideas},
        subject=part.subject or named.subject,
        number=part.number if part.number is not None else named.number,
        topic=part.topic or named.topic,
        options=part.options or named.options,
        about=part.about or named.about,
    )


def _states(scene: Scene) -> set[str]:
    states = {scene.screen}
    if scene.screen == "quiz":
        states.add("open" if scene.question_open else "marked")
    if scene.screen == "lesson":
        states.add({"idle": "quiet", "paused": "paused"}.get(scene.reading, "reading"))
    if scene.failed:
        states = {"failed"}
    return states


# --- Choosing the command ------------------------------------------------------------------------


@dataclass(frozen=True)
class _Found:
    command: str
    score: float
    part: _Part


def _best(part: _Part, states: set[str], reason: bool) -> _Found | None:
    ideas = set(part.ideas)
    if "WHY" in ideas and "open" in states:
        return None  # "Which is the correct answer?" is not a request to read the question.
    if re.search(r"\b(?:it|this)\b", part.text):
        ideas.add("IT")
    scored: dict[str, float] = {}
    for frame in FRAMES:
        if frame.screens and not states & set(frame.screens):
            continue
        if (reason and not frame.reason) or not frame.ideas <= ideas:
            continue
        if frame.exact and (part.unexplained or part.by_sound or _ASKING.match(part.text) or "WHICH" in ideas):
            continue
        left = ideas - frame.ideas - _MAY_BE_LEFT
        score = len(frame.ideas) - 0.6 * len(left) + bool(frame.ideas & part.long_ideas)
        scored[frame.command] = max(scored.get(frame.command, -9.0), score)
    if not scored:
        return None
    ranked = sorted(scored.items(), key=lambda one: -one[1])
    command, score = ranked[0]
    if score <= 0:
        return None
    rivals = [other for other, points in ranked[1:] if points == score]
    if any(not _same_wish(command, other) for other in rivals):
        return None
    return _Found(command, score, part)


def _same_wish(one: str, other: str) -> bool:
    return one == other or any({one, other} <= alike for alike in _ALIKE)


# A sentence may contain this many words that no idea explains.
_MOST_UNEXPLAINED = 2


def _chosen_option(said: _Said, parts: list[_Part], scene: Scene) -> int | None:
    """The one option the learner settles on. Hearing about an option is not choosing it."""
    if not (scene.question_open and scene.choices) or re.search(r"\bor\b", said.text):
        return None
    chosen: list[int] = []
    named: list[int] = []
    for part in parts:
        if not part.options:
            continue
        if part.refuses or part.is_report or _WRONG.search(part.text):
            continue
        # "Plants take in carbon dioxide" chooses nothing, and "take the second one" does.
        picks = "CHOOSE" in part.ideas and "READ" not in part.ideas and (
            bool(_PICKING.search(part.text)) or part.is_request or _starts_with(part, {"CHOOSE"})
        )
        if "ASKING" in part.ideas:
            return None
        if not picks and ({"READ", "AGAIN", "NOT_CLEAR", "SHOW"} & part.ideas.keys()):
            return None
        if picks and len(part.unexplained) <= 2:
            chosen.extend(part.options)
        elif not part.unexplained and not part.is_reason and not part.ideas.keys() & {"OPEN"}:
            named.extend(part.options)
    if not chosen:
        # "The leatherback is very big, so I will go with that one."
        mentioned = {option for part in parts if not part.refuses for option in part.options}
        points = any(
            "CHOOSE" in part.ideas and not part.options and not part.refuses and part.is_request and _POINTING.search(part.text)
            for part in parts
        )
        if points and len(mentioned) == 1:
            return mentioned.pop()
    # "I put hawksbill, my real answer is olive ridley".
    final = [option for part in parts if _FINAL_ANSWER.search(part.text) and not part.refuses for option in part.options]
    settled = {*final} if final else {*chosen, *named}
    return settled.pop() if len(settled) == 1 else None


_FINAL_ANSWER = re.compile(r"\bmy (?:final|real|new|correct) answer is\b")
_PICKING = re.compile(r"\b(?:choose|select|pick|mark|tick|answer|go(?:ing)? (?:with|for)|settle|(?:it|that|this) (?:is|must be|should be)|it's|chang(?:e|ing)|switch|i want|take (?:that|it|this))\b")
_TELLING = re.compile(r"\b(?:i|we|he|she|they|it|you|there|that|this|is|are|was|were|has|have|had|did|will|if)\b")
_WRONG = re.compile(r"\b(?:wrong|incorrect|not (?:right|correct))\b")


def _in_plain_words(found: _Found, parts: list[_Part], scene: Scene) -> tuple[str | None, str] | None:
    """The command id and the request in words that the rest of the app understands."""
    part = found.part
    subject = part.subject or next((other.subject for other in parts if other.subject), None)
    topic = part.topic or next((other.topic for other in parts if other.topic), None)
    named = SUBJECT_NAMES.get(subject or "")
    match found.command:
        case "OPEN_CHAPTER":
            if part.number is not None:
                # Geography and civics count their own chapters within social science.
                branch = re.search(r"\b(?:geography|civics|history)\b", part.text)
                return None, f"{branch[0] if branch else named or ''} chapter {part.number}".strip()
            if not topic:
                return None
            # "The one before the animals chapter".
            beside = re.search(rf"\b(before|after) (?:the )?(?:\w+ )?(?:{'|'.join(part.about) or '-'})\b", part.text)
            step = {"before": -1, "after": 1}[beside[1]] if beside else 0
            if not any(other.subject == topic.subject and other.number == topic.number + step for other in scene.topics):
                return None
            return None, f"{SUBJECT_NAMES[topic.subject]} chapter {topic.number + step}"
        case "OPEN_SUBJECT":
            # A reason may name the chapter: "we have a test on ratio, open that maths lesson".
            if topic and topic.subject == subject and topic is not part.topic:
                return None, f"{SUBJECT_NAMES[topic.subject]} chapter {topic.number}"
            return "OPEN_LESSON", f"open {named}"
        case "RESUME":
            if topic and not part.topic and scene.screen != "lesson" and "WHERE_I_WAS" not in part.ideas:
                return None, f"{SUBJECT_NAMES[topic.subject]} chapter {topic.number}"
            return "OPEN_LESSON", f"continue my {named} lesson" if named else "continue my lesson"
        case "OPEN_QUIZ":
            return "OPEN_QUIZ", f"start {named} quiz" if named else "start quiz"
        case "SHOW_CHAPTERS":
            return None, f"show {named} chapters" if named else "show chapters"
        case "READ_ONE":
            return (f"READ_OPTION_{'ABCD'[part.options[0]]}", part.text) if len(part.options) == 1 else None
        case command:
            return command, command.replace("_", " ").lower()


# "Is a turtle a reptile?" asks about a thing. "Can you", "is it" and "do I" are about the app.
_YES_NO_QUESTION = re.compile(r"^(?:is|are|do|does|did|was|were|can|has|have) (?!(?:you|i|we|it|this|that|these|those|my|there|the (?:answer|page|quiz|lesson))\b)\w+")


def _question_in(said: _Said, parts: list[_Part]) -> str | None:
    """The question inside "I was wondering how plants make food"."""
    if any(part.is_report for part in parts):
        return None
    # A question is about something. "How well did I do" and "what can I say" ask for a page.
    content = {word for part in parts for word in (*part.unexplained, *part.about)}
    text = said.text.replace(" , ", " ")
    asked = None
    if match := _WONDERING.search(text):
        asked = text[match.end() :]
    elif match := _TELL_ABOUT.search(text):
        rest = text[match.end() :]
        asked = f"what is {rest}" if len([word for word in rest.split() if word not in _PLAIN]) <= 6 else None
    else:
        start = next((part.text for part in parts if re.match(r"(?:what|why|how|when|where|who|which)\b", part.text)), None)
        if start:
            asked = text[text.index(start) :] if start in text else start
        elif _YES_NO_QUESTION.match(text) and not any(part.options for part in parts):
            asked = text
    return asked if asked and content & set(asked.split()) else None


def _answer_to(scene: Scene, heard: str, said: _Said, option: int | None) -> Interpretation | None:
    """What the learner says to "Say yes to submit" or "Do you want to sign out"."""
    assert scene.asked
    whole, text = normalise(heard), said.text.replace(" , ", " ")
    if _agrees(text, scene.asked):
        return Interpretation("command", 0.9, command="CONFIRM", request="yes")
    # "Yes, but wait" is neither a yes nor a no.
    if re.match(rf"{_YES}\b", whole) and not re.search(r"\b(?:no|not|never|\w+n't|cancel|stop|change)\b", whole):
        return None
    # "Don't cancel it" could go either way, so the question stays.
    if option is not None or _REPORTING.search(text) or re.search(r"\b(?:not|don't|never) (?:cancel|stop)\b", whole):
        return None
    if (
        re.match(r"(?:no|nope|nah)\b", whole)
        or _HESITATING.search(whole)
        or re.search(r"\bi (?:didn't|did not|don't|do not|never) (?:say|said|want|wanted|mean|meant|ask|asked)\b", text)
    ):
        return Interpretation("command", 0.85, command="CANCEL", request="no")
    return None


_NOT_UNDERSTOOD = Interpretation("unknown", 0.3)


_FULL = r"(?:full|long|longer|complete|detailed|entire) (?:lesson|1|one|version|chapter|unit)"
_SHORT = r"(?:short|shorter|brief) (?:lesson|1|one|version)|summary(?: (?:lesson|version))?"
_BEFORE_LENGTH = (
    r"(?:(?:ok|okay|yes|no|sorry|now|please|hey|actually|then|so|um|uh|but|and|can|could|you|i|i'm|i'd|we|want|need|would|like|mean|meant|to|for"
    r"|let|us|let's|open|show|start|give|get|bring|find|go|take|me|see|learn|study|do|the|a|an|that|this|my|instead|not the (?:short|summary)(?: (?:1|one|lesson))?) )*"
)
_ABOUT_WORDS = r"(?:on|about|of|for|in|from|called)"
_LENGTH_FIRST = re.compile(
    rf"{_BEFORE_LENGTH}(?:(?P<full>{_FULL})|(?P<short>{_SHORT}))(?: (?:please|now|instead|then))*(?: (?:{_ABOUT_WORDS} )?(?:the )?(?P<rest>.+?))?(?: (?:please|now|instead))*"
)
_LENGTH_LAST = re.compile(rf"{_BEFORE_LENGTH}(?:read (?:the )?)?(?P<rest>(?:\w+ ){{1,6}}?)(?:(?P<full>{_FULL})|(?P<short>{_SHORT}))(?P<number> (?:chapter|unit) \w+)?(?: please| now)*")
_READ_LENGTH = re.compile(rf"(?:please |can you |could you )*read (?:out |me )?(?:the )?(?P<full>{_FULL}) {_ABOUT_WORDS} (?:the )?(?P<rest>.+)")
# "The full lesson on plants is hard" tells something.
_NOT_A_NAME = re.compile(
    r"\b(?:is|are|was|were|has|have|had|will|not|don't|didn't|no|never|because|if|but|then|or|when|why|how|he|she|they|you|i|we|said|says|told|tomorrow|yesterday|already|finished)\b"
)


def _length_wanted(text: str, scene: Scene) -> Interpretation | None:
    """ "Full lesson on plants" as "full lesson science chapter 4 about plants".

    The chapter is worked out by the same rules as in "open plants". Where they find none, the words
    of the learner go on, and the curriculum decides whether they name one lesson, several or none.
    """
    plain = " ".join(re.sub(r"[^\w' ]", " ", normalise(text)).split())
    match = _LENGTH_FIRST.fullmatch(plain) or _READ_LENGTH.fullmatch(plain) or _LENGTH_LAST.fullmatch(plain)
    if not match:
        return None
    if scene.question_open and re.search(r"\b(?:1|one)\b", match["full"] or match.groupdict().get("short") or ""):
        return None  # "The long one" describes an option.
    rest = f"{(match['rest'] or '').strip()}{match.groupdict().get('number') or ''}"
    titled = any(rest == re.sub(r"^the ", "", normalise(topic.title)) for topic in scene.topics)  # "What is history".
    if not titled and re.search(r"\b(?:is|are|was|were)\b", rest):
        return _NOT_UNDERSTOOD
    if not titled and _NOT_A_NAME.search(rest) or len(rest.split()) > 8:
        return None
    if "short" in match.groupdict() and match["short"]:
        # A summary is what "open plants" opens, so only the bare words need a meaning here.
        return None if rest else Interpretation("unknown", 0.85, request="short lesson")
    if not rest:
        return Interpretation("unknown", 0.85, request="full lesson")
    place = _interpret(f"open {rest}", scene).request or ""
    branch = re.search(r"\b(?:history|geography|civics)\b", rest)
    if re.search(r" chapter \d+$", f" {place}"):
        # The exact rules read "chapter 4" from the words, and may leave them as they are.
        return Interpretation("unknown", 0.85, request=f"full lesson {place.removeprefix('open ')} about {rest}")
    subject = next((name for name, names in _SUBJECTS.items() if re.fullmatch(rf"(?:{names})(?: lessons?)?", rest)), None)
    if subject:
        return Interpretation("unknown", 0.85, request=f"full lesson {branch[0] if branch else SUBJECT_NAMES[subject]}")
    return Interpretation("unknown", 0.8, request=f"full lesson about {rest}")


# --- Said, but not asked for ---------------------------------------------------------------------

_GOES_SOMEWHERE = frozenset({"OPEN_SUBJECT", "OPEN_CHAPTER", "OPEN_QUIZ", "RESUME", "SHOW_CHAPTERS", "NEXT_CHAPTER", "PREV_CHAPTER", "READ_LESSON"})
# These change the page. Naming one of them is not enough: the learner has to ask for it now.
_MOVES = _GOES_SOMEWHERE | {
    "GO_BACK", "OPEN_DASHBOARD", "SHOW_PROGRESS", "OPEN_LESSON", "START_LESSON", "SELECT_SUBJECT", "OPEN_VOICE_ASSISTANT",
    "NEXT_CONCEPT", "PREV_CONCEPT", "NEXT_QUESTION", "TRY_AGAIN", "LOG_OUT",
}
_I_DID_NOTHING = "Okay, I did nothing. Tell me what you would like to do."
_WHEN = r"(?:(?:for (?:my )?homework|yesterday|today|last (?:week|time|night|year)|this morning|before|earlier|in (?:class|school)|then|so|and|but|well|ok|okay) )*"
# "We had to read it", "I already did the quiz", "I was going to say go home".
_HAPPENED = re.compile(
    rf"^{_WHEN}(?:i|we|he|she|they|you|nobody|no one|someone|somebody|everyone)(?: (?:have|had|has|just|also|only|already|nearly|almost|never|all))*"
    r" (?:had to|(?:was|were) (?:(?:going|about) to|reading|studying|doing|learning)|went|opened|did|finished|completed|studied|learnt|learned|visited|started|saw|(?<!\bi )said|thought|asked)\b"
)
# "Can wait" and "tomorrow" put off what is named just before them.
_PUT_OFF = re.compile(r"\b(?:can wait|tomorrow|later(?: on)?|tonight|next week|(?:some )?(?:other|another) (?:time|day)|after (?:lunch|dinner|school|class)|not now|not today)$|^(?:maybe )?(?:later|tomorrow) (?:i|we)\b")
_BECAUSE_OF_IT = re.compile(r"\b(?:i|we|my|our|there)(?: \w+)? (?:have|has|had|is|are|am|'ve)\b|\b(?:because|since|test|exam)\b")
# "Open science, actually no", "go home, no wait", "open maths, forget it".
_TAKEN_BACK = re.compile(
    r"\w (?<!\bor )(?<!\bis )(?<!\bare )(?<!\bsay )(?<!\bsaid )(?<!\bthere's )(?:(?:actually|oh|sorry|wait|but) )*(?:(?:no|nope)(?: (?:no|wait|sorry|don't|stop|stay(?: here)?|leave it|not now))*|forget (?:it|that)|never mind|leave it|(?:but )?wait)$"
)
# "If I say open geometry, will you know what I mean" quotes the words.
_QUOTED = re.compile(r"^(?:so |and )?(?:if|when|whenever) (?:i|we|you) (?:say|said|ask|tell|type|press)\b|\b(?:book|page|screen|computer|board|story|nobody|no one) (?:says?|said|asks?|asked|tells?|told)\b")
_WAS_IT = re.compile(r"^(?:was|were|did) (?:it|that|this|we|i|you|the)\b")
_ASKED_NOW = re.compile(
    rf"\b(?:please|kindly|(?:can|could|will|would) you|let(?:'s| us| me)|(?:i|we) (?:want|need)(?: to)?|(?:i'd|i would) like(?: to)?|(?:so|then|now|and|but) (?:now |please |just )?(?:{_VERBS}))\b"
)
_FAMILY = "brother|sister|cousin|friend|classmate|mother|father|mom|mum|dad|teacher|partner"
# "Yes. No, wait." Anything after a yes that takes it back. This looks at the whole sentence as it
# was heard, because finding the final wish removes "no, wait" as a false start.
_DOUBTED_YES = re.compile(
    rf"\b(?:{_YES}|confirm|submit)\b.*\b(?:no|nope|nah|not|never|\w+n't|cancel|stop|change|wait|hold on|hang on"
    r"|sorry|actually|later|maybe|oops|but|one (?:second|minute|moment))\b"
)
_ANOTHER_LEARNER = re.compile(
    rf"\b(?:(?:{_FAMILY})s?(?:'s?)?|his|her|their|(?!(?:today|yesterday|week|month|year|it|that|what|let|here|there|chapter|lesson|quiz|test|subject|science|maths|english)'s)\w+'s)"
    r" (?:\w+ )?(?:progress|marks|scores?|points|results?|report|stars)\b"
)


def _only_mentioned(text: str) -> str | None:
    """What to say when a sentence names a move without asking for it now.

    This looks at what governs the action, and never at the topic. A request elsewhere in the
    sentence, as in "we did plants yesterday, so open animals", still counts.
    """
    whole = without_repeats(normalise(text))
    if _ANOTHER_LEARNER.search(whole):
        return "I can only show your own progress. Say show my progress to see it."
    if _TAKEN_BACK.search(whole) and not text.rstrip().endswith("?"):
        return _I_DID_NOTHING
    clauses = [normalise(clause) for clause in re.split(r"[,.;:!?…—–]+(?=\s|$)", text) if normalise(clause)]
    if _QUOTED.search(whole) and not _ASKED_NOW.search(re.sub(r"\b(?:will|would|can|could) you (?:know|understand|hear|do|open|go)\b.*$", "", whole)):
        return _I_DID_NOTHING
    # A pause may be missing from what was recognised, so a new request is also looked for inside a clause.
    mentions = [
        clause for clause in clauses
        if (told := _HAPPENED.search(clause)) and not _ASKED_NOW.search(clause[told.end() :])
        or (put_off := _PUT_OFF.search(clause)) and not _BECAUSE_OF_IT.search(clause[: put_off.start()])
    ]
    return _I_DID_NOTHING if mentions and len(mentions) == len(clauses) else None


def interpret(text: str, scene: Scene) -> Interpretation:
    """What the learner asks for, given what is on the screen."""
    found = _with_length(text, scene)
    if found.command == "CONFIRM" and _DOUBTED_YES.search(normalise(text)):
        # A sent answer cannot be taken back, so the question is asked again instead.
        return Interpretation("command", 0.85, command="CANCEL", request="no") if _HESITATING.search(normalise(text)) else _NOT_UNDERSTOOD
    moves = found.command in _MOVES or found.command is None and found.request is not None and found.intent == "unknown"
    if not moves:
        return found
    if _WAS_IT.match(normalise(text)) and not _ASKED_NOW.search(normalise(text)):
        return Interpretation("question", 0.8, request=normalise(text))
    if reply := _only_mentioned(text):
        return Interpretation("unknown", 0.5, reply=reply)
    return found


def _with_length(text: str, scene: Scene) -> Interpretation:
    if scene.asked is None:
        if wanted := _length_wanted(text, scene):
            return wanted
        # "Don't read the summary, open the full lesson on plants".
        said = _final_wish(text)
        last = said.text.split(" , ")[-1]
        if (said.earlier or _REFUSING.match(said.text)) and last and (wanted := _length_wanted(last, scene)):
            return wanted
    return _interpret(text, scene)


def _interpret(text: str, scene: Scene) -> Interpretation:
    """The exact rules first, and then the meaning of the parts."""
    exact = interpret_text(text, scene.screen == "quiz")
    if exact.command and re.search(r"\bor\b", text, re.IGNORECASE) and (question := unclear_navigation(text)):
        return Interpretation("unknown", 0.8, reply=question)  # "The maths quiz or the English quiz".
    if exact.command and not (scene.asked and exact.command != "CONFIRM" and re.match(rf"{_YES}\b", normalise(text))):
        return exact
    whole = normalise(text)
    if _TO_FAMILY.match(whole) or _ABOUT_TALKING.search(whole):
        return exact if exact.reply and not exact.guess else _NOT_UNDERSTOOD
    said = _final_wish(text)
    parts = _parts(said, scene)
    option = _chosen_option(said, parts, scene)
    if scene.asked:
        if answer := _answer_to(scene, text, said, option):
            return answer
        if re.match(rf"{_YES}\b", said.text):
            return _NOT_UNDERSTOOD  # "Yes, and after that the next question": nothing is sent on a guess.
    if not parts:
        return exact
    # A reply such as "Okay, I did nothing" stands, unless something else was asked for after it.
    found = _found_in(parts, scene)
    # "I don't need the full lesson, read this part": the refusal was heard, and so is the request.
    also_asks = not any(part.ideas.keys() & {"SUBMIT", "SIGN_OUT"} for part in parts)
    if exact.reply and not exact.guess and not said.earlier:
        if not also_asks or not any(one.score >= 2 and one.part.is_request for one in found):
            return exact
    if re.search(r"\bor\b", said.text) and len({part.subject for part in parts if part.subject and not part.refuses}) > 1:
        return exact  # "Open maths or English" has to be asked about.
    if option is not None:
        letter = "ABCD"[option]
        return Interpretation("quiz_answer", 0.85, answer=text, request=f"option {letter}", option=letter)
    if said.earlier:
        final = interpret_text(said.text, scene.screen == "quiz")
        if final.command and final.command != "CONFIRM":
            return replace(final, confidence=min(final.confidence, 0.85))

    if not found and said.earlier and len(parts) == 1 and parts[0].ideas.keys() <= {"SUBJECT", "ONE"} and parts[0].subject and not parts[0].unexplained:
        found = [_Found("OPEN_SUBJECT", 1, parts[0])]  # "Not science, maths".
    question = _question_in(said, parts)
    if question and not (found and found[0].score >= 2):
        return Interpretation("question", 0.8, request=question)
    if not found or any(not _same_wish(found[0].command, other.command) for other in found[1:]):
        return exact
    if found[0].command in NEEDS_PLAIN_WORDS and _HESITATING.search(whole):
        return exact
    plain = _in_plain_words(found[0], parts, scene)
    if plain is None:
        return exact
    command, request = plain
    if command is None:
        return Interpretation("unknown", 0.8, request=request)
    return Interpretation("command", 0.8, command=command, request=request)


def _found_in(parts: list[_Part], scene: Scene) -> list[_Found]:
    """What each request asks for. Without a request, a reason such as "too fast" may be enough."""
    states = _states(scene)
    requests = [part for part in parts if not part.is_reason and not part.is_report and not part.refuses]
    asked_for = [part for part in requests if part.is_request] or [part for part in requests if "ASKING" in part.ideas]
    # "Is it the same to say next chapter and next idea": the rest belongs to the question.
    if len(parts) > 1 and parts[1].same_clause and parts[0].ideas.keys() & {"ASKING"} and not _REQUESTING.search(parts[0].text):
        asked_for = [part for part in asked_for if part is parts[0] or _REQUESTING.search(part.text)]
    found: list[_Found] = []
    for part in asked_for or (requests if len(parts) == 1 and not _DID.match(parts[0].text) else []):
        best = _best(part, states, reason=False)
        if full := _with_reference(part, parts):
            better = _best(full, states, reason=False)
            best = better if better and (best is None or better.score > best.score) else best
        if best and len(part.unexplained) <= _allowed(part, best) and not (best.command in _GOES_SOMEWHERE and part.names_unknown):
            found.append(best)
    if not found and not any(_GIVES_UP.search(part.text) for part in parts):
        for part in parts:
            best = None if part.is_report or part.refuses else _best(part, states, reason=True)
            # A word that was not understood may be anything, so more unknown words are normal here.
            if best and len(part.unexplained) <= (3 if "NOT_CLEAR" in part.ideas else 1):
                found.append(best)
    return found


# "I read the next chapter at home" tells what happened.
_DID = re.compile(r"(?:i|we) (?:also |just |only )?(?:read|did|finished|studied|saw|opened|went|took|gave|had|wrote|learnt|learned|like|love)\b")
_GIVES_UP = re.compile(r"\b(?:leave (?:it|this|that)|forget (?:it|this|that)|something else|(?:a |another |some )(?:different|other) \w+)\b")


def _allowed(part: _Part, found: _Found) -> int:
    """Fewer unknown words are allowed when there is less evidence, and none in a question."""
    if "ASKING" in part.ideas:
        return 0
    if found.score < 2:
        return 0
    return min(_MOST_UNEXPLAINED, round(found.score) - 1) + bool(_REQUESTING.search(part.text))


def _begins_with_action(part: _Part) -> bool:
    return _starts_with(part, {"OPEN", "STUDY", "SHOW", "READ", "STOP", "WAIT", "CONTINUE", "AGAIN", "SKIP", "SUBMIT", "EXPLAIN", "SCROLL", "SIGN_OUT", "MIC_OFF", "RELOAD", "TEST_ME", "HINT", "HELP", "FROM_START", "NEXT", "PREVIOUS", "BACK"})


def _starts_with(part: _Part, actions: set[str]) -> bool:
    """One of the ideas is at the start, after words such as "okay now just"."""
    words = part.text.split()
    lead = 0
    for word in words:
        if word not in {"ok", "okay", "now", "then", "just", "so", "fine", "well", "hey", "alright", "right", "yes", "yeah", "and", "you", "the"}:
            break
        lead += len(word) + 1
    return any(part.ideas.get(action) in range(lead + 1) for action in actions)


# --- The scene and the chapters ------------------------------------------------------------------


def scene_of(context: dict, topics: tuple[Topic, ...] = ()) -> Scene:
    """The scene that the page describes in its voice context."""
    where = str(context.get("screen") or "")
    if context.get("active_quiz"):
        screen: Screen = "quiz"
    elif "/concept" in where or "/lesson" in where:
        screen = "lesson"
    else:
        screen = "progress" if "progress" in where else "home"
    return Scene(
        screen=screen,
        reading=context.get("reading") or "idle",
        asked=context.get("asked"),
        question=str(context.get("question") or ""),
        choices=tuple(context.get("choices") or ()),
        # A page that does not say counts as open, so nothing gives the answer away.
        question_open=screen == "quiz" and context.get("question_open") is not False,
        failed=bool(context.get("failed")),
        topics=topics,
    )


def topics_from(chapters: Iterable[tuple[str, int, str, list[str]] | tuple[str, int, str, list[str], str]]) -> tuple[Topic, ...]:
    """Topics from (subject, number, title, names of the ideas in it, text of its lessons).

    A word that several chapters share says nothing about which one is meant, so it is left out.
    """

    def words_of(shortest: int, *texts: str) -> set[str]:
        return {
            stem(word)
            for text in texts
            for word in normalise(text).split()
            if len(word) >= shortest and word not in _PLAIN and word not in _NOT_A_TOPIC
        }

    rows = [
        (subject, number, title, words_of(4, title, *ideas), words_of(5, *text))
        for subject, number, title, ideas, *text in chapters
    ]
    times = Counter(word for *_, words, _ in rows for word in words)
    taught_in = Counter(word for *_, taught in rows for word in taught)
    return tuple(
        Topic(
            subject,
            number,
            title,
            frozenset(word for word in words if times[word] == 1),
            frozenset(word for word in taught - words if taught_in[word] == 1 and not times[word]),
        )
        for subject, number, title, words, taught in rows
    )


# Words of titles that also have a common meaning in requests.
_NOT_A_TOPIC = frozenset("introduction around world what when understanding walked from system health visitor information processing geography history civics comes coming large start changed learnt taken".split())
