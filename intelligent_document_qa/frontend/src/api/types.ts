export type Role = "user" | "admin";

export interface User {
  id: string;
  username: string;
  email: string | null;
  role: Role;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface TokenOut {
  access_token: string;
  token_type: string;
}

export interface KnowledgeBaseWithCounts extends KnowledgeBase {
  document_count: number;
  chunk_count: number;
}

export type DocStatus = "pending" | "processing" | "completed" | "failed";

export interface DocumentItem {
  id: string;
  knowledge_base_id: string;
  filename: string;
  mime_type: string;
  file_size: number;
  status: DocStatus;
  error_message: string | null;
  page_count: number | null;
  char_count: number | null;
  chunk_count: number;
  created_at: string;
  processed_at: string | null;
}

export interface Page<T> {
  total: number;
  items: T[];
}

export interface ChunkItem {
  id: string;
  chunk_index: number;
  content: string;
  char_count: number;
  page_number: number | null;
  page_end: number | null;
  heading: string | null;
  has_embedding: boolean;
  embedding_dim: number | null;
  source: "text" | "ocr";
  ocr_confidence: number | null;
}

export interface ChatSource {
  rank: number;
  chunk_id: string | null;
  document_id: string | null;
  filename: string;
  page_number: number | null;
  relevance_score: number;
  snippet: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "ok" | "error" | "stopped";
  model_name: string | null;
  meta: Record<string, number> | null;
  created_at: string;
  sources: ChatSource[];
}

export interface Conversation {
  id: string;
  knowledge_base_id: string | null;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[];
}

export interface ModelConfig {
  id: string;
  name: string;
  provider: "openai" | "ollama" | "fake";
  base_url: string | null;
  model_name: string;
  has_api_key: boolean;
  api_key_masked: string | null;
  temperature: number;
  max_tokens: number | null;
  is_active: boolean;
}

export interface ActiveModel {
  source: "database" | "environment";
  name: string;
  provider: string;
  model: string | null;
}

export interface MyStats {
  knowledge_bases: number;
  documents: number;
  qa_count: number;
  conversations: number;
}

export interface Latency {
  samples: number;
  avg_ms: number | null;
  p50_ms: number | null;
  p95_ms: number | null;
}

export interface AdminStats {
  users: { total: number; active: number; admins: number };
  knowledge_bases: number;
  documents: { total: number; by_status: Record<string, number>; parse_success_rate: number | null };
  chunks: number;
  conversations: number;
  qa: {
    total: number;
    errors: number;
    per_day: { date: string; count: number }[];
    latency_total: Latency;
    latency_retrieval: Latency;
    latency_llm: Latency;
    latency_first_token: Latency;
  };
  feedback: { up: number; down: number };
  recent_errors: { time: string; action: string; detail: Record<string, unknown> | null }[];
}

export interface LogItem {
  id: number;
  time: string;
  username: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  success: boolean;
  detail: Record<string, unknown> | null;
  ip: string | null;
}
