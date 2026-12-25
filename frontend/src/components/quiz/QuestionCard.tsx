/**
 * QuestionCard — M05 Adaptive Quiz & Assessment Engine
 *
 * Renders an adaptive multiple-choice question with:
 *  - Topic and difficulty band indicator
 *  - High-contrast touch and voice choice cards (A, B, C, D)
 *  - Audio narration for the question prompt
 *  - Interactive "Need a hint?" drawer with voice read support
 *  - Submit button, with a yes or no step after a spoken submit
 */

import { motion } from 'framer-motion'
import { Check, HelpCircle, Lightbulb, Volume2 } from 'lucide-react'
import { speakText, speechSupported } from '../../speech'
import { optionLetter, questionSpeech } from '../../voice/quizAnswer'
import type { Difficulty, Question } from '../../types'

interface QuestionCardProps {
  question: Question
  selectedChoice: string | null
  onSelectChoice: (choice: string) => void
  onSubmit: () => void
  disabled?: boolean
  hintOpen: boolean
  onToggleHint: () => void
  voiceNote?: string
  /** A spoken submit is waiting for a yes. */
  confirming?: boolean
  onChangeAnswer?: () => void
}

const OPTION_THEMES = [
  { bg: 'rgba(79, 70, 229, 0.1)', text: '#4338CA', border: '#4F46E5' },
  { bg: 'rgba(5, 150, 105, 0.1)', text: '#047857', border: '#059669' },
  { bg: 'rgba(217, 119, 6, 0.1)', text: '#B45309', border: '#D97706' },
  { bg: 'rgba(225, 29, 72, 0.1)', text: '#BE123C', border: '#E11D48' },
]

const DIFFICULTY_LABELS: Record<Difficulty, { label: string; cls: string }> = {
  easy: { label: 'Foundation', cls: 'diff-easy' },
  medium: { label: 'Growing', cls: 'diff-medium' },
  hard: { label: 'Advanced', cls: 'diff-hard' },
}

export function QuestionCard({
  question,
  selectedChoice,
  onSelectChoice,
  onSubmit,
  disabled = false,
  hintOpen,
  onToggleHint,
  voiceNote = '',
  confirming = false,
  onChangeAnswer,
}: QuestionCardProps) {
  const diffInfo = DIFFICULTY_LABELS[question.difficulty] || {
    label: question.difficulty,
    cls: 'diff-medium',
  }

  const hintText = question.hint || `Focus on key principles in ${question.topic}. Think carefully about each choice!`

  return (
    <article className="quiz-card" aria-label={`Question: ${question.prompt}`}>
      {/* ── Question Header ── */}
      <div className="quiz-card__header">
        <div className="quiz-card__meta">
          <span className="quiz-card__topic">{question.topic}</span>
          <span className={`quiz-card__difficulty ${diffInfo.cls}`}>
            {diffInfo.label}
          </span>
        </div>
        <div className="quiz-card__actions">
          <button
            type="button"
            className="quiz-card__audio-btn"
            onClick={() => speakText(questionSpeech(question.prompt, question.choices))}
            aria-label="Read question aloud"
            title="Read question aloud"
            disabled={!speechSupported() || disabled}
          >
            <Volume2 size={18} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* ── Prompt ── */}
      <h2 className="quiz-card__prompt" data-voice-target="question">{question.prompt}</h2>

      {/* ── Hint Drawer ── */}
      <div className="quiz-card__hint-wrapper">
        <button
          type="button"
          className={`quiz-card__hint-toggle ${hintOpen ? 'open' : ''}`}
          onClick={onToggleHint}
          aria-expanded={hintOpen}
          id="btn-quiz-hint"
        >
          <Lightbulb size={16} aria-hidden="true" />
          <span>{hintOpen ? 'Hide Hint' : 'Need a hint?'}</span>
        </button>

        {hintOpen && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="quiz-card__hint-content"
            role="region"
            aria-label="Question Hint"
          >
            <div className="quiz-card__hint-bubble">
              <HelpCircle size={16} className="hint-icon" aria-hidden="true" />
              <p>{hintText}</p>
              {speechSupported() && (
                <button
                  type="button"
                  className="hint-speak-btn"
                  onClick={() => speakText(hintText)}
                  title="Read hint aloud"
                  aria-label="Read hint aloud"
                >
                  <Volume2 size={14} aria-hidden="true" />
                </button>
              )}
            </div>
          </motion.div>
        )}
      </div>

      {/* ── High-Contrast Choice Cards ── */}
      <div
        className="quiz-card__choices"
        data-voice-target="options"
        role="group"
        aria-label={`Options A to ${optionLetter(question.choices.length - 1)}`}
      >
        {question.choices.map((choice, index) => {
          const theme = OPTION_THEMES[index % OPTION_THEMES.length]
          const isSelected = selectedChoice === choice

          return (
            <motion.button
              key={`${index}-${choice}`}
              type="button"
              id={`quiz-option-${optionLetter(index)}`}
              className={`quiz-choice-btn ${isSelected ? 'selected' : ''}`}
              disabled={disabled}
              onClick={() => onSelectChoice(choice)}
              whileHover={{ scale: disabled ? 1 : 1.015 }}
              whileTap={{ scale: disabled ? 1 : 0.985 }}
              aria-pressed={isSelected}
              data-voice-label={`Option ${optionLetter(index)}`}
              data-voice-target={isSelected ? 'answer' : undefined}
              data-voice-says={isSelected ? `You chose option ${optionLetter(index)}: ${choice}` : undefined}
              style={
                isSelected
                  ? {
                      borderColor: theme.border,
                      boxShadow: `0 0 0 2px ${theme.border}40, 0 6px 18px ${theme.border}20`,
                    }
                  : undefined
              }
            >
              <span
                className="quiz-choice-badge"
                style={{
                  backgroundColor: theme.bg,
                  color: theme.text,
                  borderColor: isSelected ? theme.border : 'transparent',
                }}
                aria-hidden="true"
              >
                {optionLetter(index)}
              </span>
              <span className="quiz-choice-text">{choice}</span>
              {isSelected && (
                <span
                  className="quiz-choice-check"
                  style={{ backgroundColor: theme.border }}
                  aria-hidden="true"
                >
                  <Check size={14} color="#ffffff" strokeWidth={3} />
                </span>
              )}
            </motion.button>
          )
        })}
      </div>

      {/* The voice bar shows and announces the same note, so this copy is not a live region. */}
      <p className="quiz-card__voice-note">
        {voiceNote}
      </p>

      {/* ── Submit Action ── */}
      <div className="quiz-card__footer">
        <button
          type="button"
          className="button primary full-width quiz-submit-btn"
          id="btn-quiz-submit-choice"
          data-voice-target="submit"
          disabled={!selectedChoice || disabled}
          onClick={onSubmit}
        >
          {confirming ? 'Yes, Submit Answer' : selectedChoice ? 'Submit Answer' : 'Select an Option Above'}
        </button>
        {confirming && (
          <button
            type="button"
            className="button secondary full-width"
            id="btn-quiz-change-answer"
            disabled={disabled}
            onClick={onChangeAnswer}
          >
            Change Answer
          </button>
        )}
      </div>
    </article>
  )
}
