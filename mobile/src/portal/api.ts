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
  phoneVerified?: boolean;
  claimed?: boolean;
  parentEmail?: string | null;
  parentPhone?: string | null;
  // Youth only, as YYYY-MM-DD.
  birthDate?: string | null;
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
  birthDate: string;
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

async function call<T>(path: string, body?: unknown, method?: 'PUT' | 'DELETE'): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'),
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

// Minutes after midnight in the coach's time zone: [[540, 720]] is 9 AM to noon.
// A third item names a location: [540, 720, 3] is 9 AM to noon at location 3.
export type TimeRange = [number, number] | [number, number, number];
export type Ranges = TimeRange[];

export type CoachLocation = { id: number; name: string; address: string; archived: boolean };

export type CoachEvent = {
  id: number;
  title: string;
  description: string;
  date: string;
  start: number;
  end: number;
  locationId: number;
  locationName: string;
};

export type EventFields = Omit<CoachEvent, 'id' | 'locationName'>;

export type Availability = {
  timezone: string;
  // Monday is "0", Sunday is "6".
  weekly: Record<string, Ranges>;
  daysOff: string[];
};

export type CalendarDay = { date: string; ranges: Ranges; holiday: string | null; override: boolean; events: CoachEvent[] };

export type HolidayOption = {
  key: string;
  name: string;
  group: 'public' | 'federal' | 'other';
  dates: string[];
  // The festival this goes with, like Chol HaMoed with Passover. It can only be taken off along with it.
  partOf: string | null;
};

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
  changeAccountType: (type: UserType, password?: string) => call<ApiUser>('/api/auth/account-type/', { type, password }),
  changePassword: (currentPassword: string, newPassword: string) =>
    call<void>('/api/auth/password/', { currentPassword, newPassword }),
  verifyEmailStart: () => call<{ detail: string }>('/api/auth/verify-email/start/', {}),
  verifyEmailConfirm: (code: string) => call<ApiUser>('/api/auth/verify-email/confirm/', { code }),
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
  availability: () => call<Availability>('/api/availability/'),
  saveAvailability: (changes: Partial<Availability>) => call<Availability>('/api/availability/', changes, 'PUT'),
  availabilityCalendar: (start: string, days: number) =>
    call<{ timezone: string; days: CalendarDay[] }>(`/api/availability/calendar/?start=${start}&days=${days}`),
  setDateHours: (date: string, ranges: Ranges) => call<CalendarDay>(`/api/availability/dates/${date}/`, { ranges }, 'PUT'),
  clearDateHours: (date: string) => call<CalendarDay>(`/api/availability/dates/${date}/`, undefined, 'DELETE'),
  locations: () => call<CoachLocation[]>('/api/locations/'),
  addLocation: (name: string, address: string) => call<CoachLocation>('/api/locations/', { name, address }),
  editLocation: (id: number, name: string, address: string) =>
    call<CoachLocation>(`/api/locations/${id}/`, { name, address }, 'PUT'),
  removeLocation: (id: number) => call<void>(`/api/locations/${id}/`, undefined, 'DELETE'),
  events: () => call<CoachEvent[]>('/api/events/'),
  addEvent: (fields: EventFields) => call<CoachEvent>('/api/events/', fields),
  editEvent: (id: number, fields: EventFields) => call<CoachEvent>(`/api/events/${id}/`, fields, 'PUT'),
  deleteEvent: (id: number) => call<void>(`/api/events/${id}/`, undefined, 'DELETE'),
  holidays: (year: number) => call<HolidayOption[]>(`/api/availability/holidays/?year=${year}`),
  loginLink: (userId: number) => call<{ url: string; expiresAt: number }>('/api/auth/login-links/', { userId }),
};

// Dates of birth are typed as MM/DD/YYYY and sent as YYYY-MM-DD. Returns null if it isn't a date.
export function toIsoDate(text: string) {
  const m = text.trim().match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/) ?? text.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return null;
  const [year, month, day] = m[3]?.length === 4 ? [m[3], m[1], m[2]] : [m[1], m[2], m[3]];
  const iso = `${year}-${month.padStart(2, '0')}-${day.padStart(2, '0')}`;
  const d = new Date(`${iso}T00:00:00Z`);
  return isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== iso ? null : iso;
}

export function showDate(iso: string) {
  const [year, month, day] = iso.split('-');
  return `${month}/${day}/${year}`;
}

export function ageOn(iso: string, today = new Date()) {
  const [year, month, day] = iso.split('-').map(Number);
  const hadBirthday = today.getMonth() + 1 > month || (today.getMonth() + 1 === month && today.getDate() >= day);
  return today.getFullYear() - year - (hadBirthday ? 0 : 1);
}

export const fullName = (u: Pick<ApiUser, 'firstName' | 'lastName'>) => `${u.firstName} ${u.lastName}`.trim() || 'No name';
