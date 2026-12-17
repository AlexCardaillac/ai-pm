// The chat feature's API types, all generated from the backend's OpenAPI schema.
import type { Schemas } from '../../api/client.ts'

export type Thread = Schemas['ThreadOut']
export type ThreadMessages = Schemas['ThreadMessages']
export type ChatMessage = Schemas['ChatMessageOut']
export type ToolCall = Schemas['ToolCallOut']
export type ToolTaskRef = Schemas['ToolTaskRef']
export type Task = Schemas['TaskOut']
export type ApprovalAction = Schemas['ApprovalAction']
export type Approval = Schemas['ApprovalOut']
export type Usage = Schemas['UsageOut']
export type Decision = Schemas['Decision']
export type ChatEvent = Schemas['ChatStreamEvent']
export type ChatError = Schemas['ErrorData']
