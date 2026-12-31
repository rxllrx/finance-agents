// Browser requests use the same-origin prefix forwarded by Next.js to FastAPI.
const BACKEND_PREFIX = "/backend";

export const apiPaths = {
  filingAgentQuestions: `${BACKEND_PREFIX}/api/filing-agent/questions`,
  filingAgentQuestionsStream: `${BACKEND_PREFIX}/api/filing-agent/questions/stream`,
  filingAgentRuns: `${BACKEND_PREFIX}/api/filing-agent/runs`,
  filingAgentRun: (runIdentifier: number) =>
    `${BACKEND_PREFIX}/api/filing-agent/runs/${runIdentifier}`,
  filingAgentConversations: `${BACKEND_PREFIX}/api/filing-agent/conversations`,
  filingAgentConversation: (threadIdentifier: string) =>
    `${BACKEND_PREFIX}/api/filing-agent/conversations/${threadIdentifier}`,
} as const;
