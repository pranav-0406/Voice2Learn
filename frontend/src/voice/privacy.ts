const DIGIT = '(?:\\d|zero|oh|one|two|three|four|five|six|seven|eight|nine)'
const MAY_BE_A_PIN = new RegExp(
  `\\b(?:pin|password|passcode)\\b|^\\W*(?:${DIGIT}[^a-z\\d]*){4,}$`,
  'i'
)

/** What was heard, unless it may be a PIN. This text is shown on screen and read aloud. */
export const showable = (heard: string) =>
  MAY_BE_A_PIN.test(heard) ? 'something that may be private' : heard
