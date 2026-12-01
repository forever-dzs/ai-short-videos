import type { ISODateString, UUID } from "@/interface/common";

export interface User {
  id: UUID;
  phone: string;
  status: "ACTIVE" | "DISABLED";
  created_at: ISODateString;
}

export interface LoginPayload {
  phone: string;
  password: string;
}

export interface RegisterPayload extends LoginPayload {
  confirmPassword: string;
}

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
  session_expires_in: number;
  user: User;
}
