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
  onAsk: (question: string) => void;
};

const FilingAgentQuestionForm = ({
  isLoading,
  questionInputReference,
  onAsk,
}: FilingAgentQuestionFormProps) => {
  const [question, setQuestion] = useState("");
  const trimmedQuestion = question.trim();
  const isQuestionTooShort = trimmedQuestion.length < MINIMUM_QUESTION_LENGTH;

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
              placeholder="What did Microsoft say about capital spending in its latest 10-Q?"
              onChange={(event) => setQuestion(event.target.value)}
            />
          </Field>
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
