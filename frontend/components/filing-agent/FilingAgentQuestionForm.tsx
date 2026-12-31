import { type RefObject, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldLabel } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";

import { Loader2 } from "lucide-react";

// The backend accepts 3 to 500 characters (FilingAgentQuestionRequest).
const MINIMUM_QUESTION_LENGTH = 3;
const MAXIMUM_QUESTION_LENGTH = 500;

const EXAMPLE_QUESTIONS = [
  "What was Microsoft's revenue in its latest quarter?",
  "Quote a competition risk from Microsoft's latest 10-K.",
  "Summarize the Risk Factors in Microsoft's latest 10-K.",
];

type FilingAgentQuestionFormProps = {
  isLoading: boolean;
  // Points at the question box so the page can move the keyboard focus to it.
  questionInputReference: RefObject<HTMLTextAreaElement | null>;
  // The finished turns of the open conversation; 0 when none is open.
  conversationTurnCount: number;
  // A stopped, failed or saved result is on the page, so the next question starts a new conversation.
  isConversationEnded: boolean;
  // The conversation on the page was saved and can be read but not continued.
  isReadOnlyConversation: boolean;
  onNewConversation: () => void;
  onAsk: (question: string) => void;
};

const FilingAgentQuestionForm = ({
  isLoading,
  questionInputReference,
  conversationTurnCount,
  isConversationEnded,
  isReadOnlyConversation,
  onNewConversation,
  onAsk,
}: FilingAgentQuestionFormProps) => {
  const [question, setQuestion] = useState("");
  const trimmedQuestion = question.trim();
  const isQuestionTooShort = trimmedQuestion.length < MINIMUM_QUESTION_LENGTH;
  const isConversationOpen = conversationTurnCount > 0;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Ask about SEC filings</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            // Pressing Enter in a form submits it even when the button is disabled.
            if (isLoading || isQuestionTooShort) return;
            onAsk(trimmedQuestion);
          }}
        >
          <Field>
            <FieldLabel htmlFor="filing-agent-question">Question</FieldLabel>
            <Textarea
              id="filing-agent-question"
              ref={questionInputReference}
              value={question}
              maxLength={MAXIMUM_QUESTION_LENGTH}
              rows={3}
              placeholder={
                isConversationOpen
                  ? "Ask a follow-up, or start a new conversation…"
                  : "What did Microsoft say about capital spending in its latest 10-Q?"
              }
              onChange={(event) => setQuestion(event.target.value)}
            />
          </Field>
          {/* The live region stays mounted so a change of the line is announced. */}
          <div
            aria-live="polite"
            className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground empty:hidden"
          >
            {isConversationOpen && (
              <>
                <span>
                  Follow-ups continue this conversation (
                  {conversationTurnCount === 1
                    ? "1 turn"
                    : `${conversationTurnCount} turns`}
                  ).
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={onNewConversation}
                >
                  New conversation
                </Button>
              </>
            )}
            {isConversationEnded && (
              <span>
                {isReadOnlyConversation
                  ? "This conversation can be read but not continued. The next question starts a new one."
                  : "The next question starts a new conversation."}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <span>Try:</span>
              {EXAMPLE_QUESTIONS.map((exampleQuestion) => (
                <Button
                  key={exampleQuestion}
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-auto max-w-full shrink whitespace-normal py-1 text-left"
                  onClick={() => setQuestion(exampleQuestion)}
                >
                  {exampleQuestion}
                </Button>
              ))}
            </div>
            <Button
              type="submit"
              className="w-full sm:w-auto"
              disabled={isLoading || isQuestionTooShort}
            >
              {isLoading ? (
                <>
                  <Loader2 className="animate-spin" aria-hidden="true" />{" "}
                  Asking...
                </>
              ) : (
                "Ask"
              )}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
};

export default FilingAgentQuestionForm;
