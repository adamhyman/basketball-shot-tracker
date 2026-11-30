// The Django API, as the parents and coaches website uses it.
import AsyncStorage from '@react-native-async-storage/async-storage';

import { type ReboundKind, type ShotResult } from '../model';

// Set EXPO_PUBLIC_API_URL when building for the web; while developing, Django runs on port 8000.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '');

const TOKEN_KEY = 'portal-token';

export type UserType = 'player' | 'coach' | 'youth' | 'parent';

// Ids are numbers the server assigns.
export type ApiUser = {
  id: number;
  firstName: string;
  lastName: string;
  type: UserType;
  email?: string | null;
  phone?: string | null;
  emailVerified?: boolean;
  claimed?: boolean;
  parentEmail?: string | null;
  parentPhone?: string | null;
  updatedAt?: number;
};

export type ApiLink = {
  id: number;
  managerId: number;
  memberId: number;
  role: 'coach' | 'parent';
  updatedAt: number;
  deleted: boolean;
};

type ApiRecord = { id: number; playerId: number; date: number };

export type SyncData = {
  users: ApiUser[];
  links: ApiLink[];
  shots: (ApiRecord & { x: number; y: number; result: ShotResult })[];
  freeThrows: (ApiRecord & { made: boolean })[];
  rebounds: (ApiRecord & { kind?: ReboundKind })[];
  managers: ApiUser[];
};

export type Rejected = { type: string; id: number | null; clientId: string | null; reason: string };

export type YouthFields = {
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  parentEmail: string;
  parentPhone: string;
};

export type InviteInfo = {
  youth: ApiUser;
  invitedBy: ApiUser;
  email: string | null;
  phone: string | null;
  hasAccount: boolean;
};

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

let token: string | null = null;
let onSignedOut = () => {};

export async function loadToken() {
  try {
    token = await AsyncStorage.getItem(TOKEN_KEY);
  } catch {
    token = null;
  }
  return token;
}

export async function saveToken(value: string | null) {
  token = value;
  try {
    if (value) await AsyncStorage.setItem(TOKEN_KEY, value);
    else await AsyncStorage.removeItem(TOKEN_KEY);
  } catch {
    // Still logged in for this visit.
  }
}

// Called when the server stops accepting the saved token, e.g. after logging out on another device.
export function whenSignedOut(listener: () => void) {
  onSignedOut = listener;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Token ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Couldn't reach the server. Check your connection and try again.", 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && token) {
      await saveToken(null);
      onSignedOut();
    }
    throw new ApiError(data.error ?? data.detail ?? `Something went wrong (${res.status}).`, res.status);
  }
  return data as T;
}

type Session = { token: string; user: ApiUser };

export type NewAccount = {
  firstName: string;
  lastName: string;
  type: UserType;
  email: string;
  phone: string;
  password: string;
};

type SyncResponse = { cursor: number; changes: SyncData; rejected: Rejected[] };

export const api = {
  login: (identifier: string, password: string) => call<Session>('/api/auth/login/', { identifier, password }),
  register: (account: NewAccount) => call<Session>('/api/auth/register/', account),
  me: () => call<ApiUser>('/api/auth/me/'),
  logout: () => call<void>('/api/auth/logout/', {}),
  // Everything this user can see. The website keeps nothing between visits, so it always asks from the start.
  load: () => call<SyncResponse>('/api/sync/', { cursor: 0, changes: {} }),
  // Saves changes and answers with everything this user can see, as saved.
  save: (changes: Partial<Record<'users' | 'links', object[]>>) => call<SyncResponse>('/api/sync/', { cursor: 0, changes }),
  // Accounts can only be made online, so a youth gets their id from the server right away.
  addYouth: (fields: YouthFields) => call<{ user: ApiUser; link: ApiLink }>('/api/auth/youth/', fields),
  inviteParent: (youthId: number, via: 'email' | 'phone') =>
    call<{ detail?: string; phone?: string; message?: string; url?: string }>('/api/auth/parent-invites/', { youthId, via }),
  inviteInfo: (inviteToken: string) => call<InviteInfo>('/api/auth/parent-invites/info/', { token: inviteToken }),
  acceptInvite: (inviteToken: string) => call<{ youth: ApiUser }>('/api/auth/parent-invites/accept/', { token: inviteToken }),
  loginLink: (userId: number) => call<{ url: string; expiresAt: number }>('/api/auth/login-links/', { userId }),
};

export const fullName = (u: Pick<ApiUser, 'firstName' | 'lastName'>) => `${u.firstName} ${u.lastName}`.trim() || 'No name';
