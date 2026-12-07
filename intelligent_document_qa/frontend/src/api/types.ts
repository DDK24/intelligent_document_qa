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
