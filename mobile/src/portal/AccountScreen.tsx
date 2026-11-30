import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { useTheme } from '../theme';
import { ageOn, api, ApiError, fullName, showDate, type ApiUser, type UserType } from './api';
import { Button, Card, Choice, Field, Message } from './ui';

const TYPE_LABEL: Record<UserType, string> = { player: 'Player', coach: 'Coach', parent: 'Parent', youth: 'Youth player' };

const ADULT_TYPES: { key: UserType; label: string }[] = [
  { key: 'player', label: 'Player' },
  { key: 'coach', label: 'Coach' },
  { key: 'parent', label: 'Parent' },
];

// Matches the server: a youth this old, with a verified email or phone, may switch to an adult account.
const ADULT_ACCOUNT_AGE = 14;

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success' } | null;

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}>
      <Text style={{ width: 160, color: t.muted, fontWeight: '600' }}>{label}</Text>
      <View style={{ flex: 1, minWidth: 200 }}>{children}</View>
    </View>
  );
}

function Badge({ ok, text }: { ok: boolean; text: string }) {
  return (
    <Text
      style={{
        alignSelf: 'flex-start',
        marginTop: 4,
        paddingHorizontal: 8,
        paddingVertical: 2,
        borderRadius: 10,
        fontSize: 12,
        fontWeight: '700',
        backgroundColor: ok ? '#d3f9d8' : '#fff3bf',
        color: ok ? '#2b8a3e' : '#8a5a00',
      }}
    >
      {text}
    </Text>
  );
}

function Profile({ user, onSaved }: { user: ApiUser; onSaved: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [editing, setEditing] = useState(false);
  const [firstName, setFirstName] = useState(user.firstName);
  const [lastName, setLastName] = useState(user.lastName);
  const [email, setEmail] = useState(user.email ?? '');
  const [phone, setPhone] = useState(user.phone ?? '');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const startEditing = () => {
    setFirstName(user.firstName);
    setLastName(user.lastName);
    setEmail(user.email ?? '');
    setPhone(user.phone ?? '');
    setNote(null);
    setEditing(true);
  };

  const save = async () => {
    if (!email.trim() && !phone.trim()) {
      setNote({ text: 'Keep an email or phone number, so you can log in.', kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      const res = await api.save({
        users: [{ id: user.id, type: user.type, firstName, lastName, email, phone, updatedAt: Date.now() }],
      });
      const rejected = res.rejected.find((r) => r.id === user.id);
      if (rejected) {
        setNote({ text: rejected.reason, kind: 'error' });
        return;
      }
      onSaved(await api.me());
      setEditing(false);
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const text = { color: t.text, fontSize: 16 };
  const empty = <Text style={{ color: t.muted, fontSize: 16 }}>Not added</Text>;

  return (
    <Card title="Profile">
      {note && <Message text={note.text} kind={note.kind} />}
      {editing ? (
        <>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
            <Field label="First name" value={firstName} onChangeText={setFirstName} autoComplete="given-name" />
            <Field label="Last name" value={lastName} onChangeText={setLastName} autoComplete="family-name" />
          </View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
            <Field
              label="Email"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              inputMode="email"
              autoComplete="email"
              hint={email.trim().toLowerCase() !== (user.email ?? '') ? "You'll need to verify the new address." : undefined}
            />
            <Field label="Phone" value={phone} onChangeText={setPhone} inputMode="tel" autoComplete="tel" />
          </View>
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button label="Save" onPress={save} busy={busy} />
            <Button label="Cancel" kind="secondary" onPress={() => setEditing(false)} />
          </View>
        </>
      ) : (
        <>
          <Row label="Name">
            <Text style={text}>{fullName(user)}</Text>
          </Row>
          <Row label="Email">
            {user.email ? (
              <>
                <Text style={text}>{user.email}</Text>
                <Badge ok={!!user.emailVerified} text={user.emailVerified ? 'Verified' : 'Not verified'} />
              </>
            ) : (
              empty
            )}
          </Row>
          <Row label="Phone">{user.phone ? <Text style={text}>{user.phone}</Text> : empty}</Row>
          <Row label="Account type">
            <Text style={text}>{TYPE_LABEL[user.type]}</Text>
          </Row>
          {user.type === 'youth' && (
            <Row label="Date of birth">
              <Text style={text}>{user.birthDate ? `${showDate(user.birthDate)} (age ${ageOn(user.birthDate)})` : 'Not added'}</Text>
            </Row>
          )}
          {user.type === 'youth' && (
            <Row label="Parent">
              <Text style={text}>{[user.parentEmail, user.parentPhone].filter(Boolean).join(' · ') || 'Not added'}</Text>
              <Text style={{ color: t.muted, fontSize: 13, marginTop: 4 }}>Your coach or parent sets this.</Text>
            </Row>
          )}
          <View style={{ marginTop: 12 }}>
            <Button label="Edit profile" kind="secondary" onPress={startEditing} />
          </View>
        </>
      )}
    </Card>
  );
}

function AccountType({ user, onChanged }: { user: ApiUser; onChanged: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const youth = user.type === 'youth';
  const [type, setType] = useState<UserType>(youth ? 'player' : user.type);
  const [password, setPassword] = useState('');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const age = user.birthDate ? ageOn(user.birthDate) : null;
  const verified = !!(user.email && user.emailVerified) || !!(user.phone && user.phoneVerified);
  const needs: string[] = [];
  if (youth) {
    if (age === null) needs.push('your coach or parent to add your date of birth');
    else if (age < ADULT_ACCOUNT_AGE) needs.push(`to be ${ADULT_ACCOUNT_AGE}`);
    if (!verified) needs.push(user.email ? 'to verify your email (below)' : 'an email address, verified');
  }
  const needsPassword = youth && !user.claimed;
  const body = { color: t.mutedStrong, marginBottom: 12, lineHeight: 20 };

  const save = async () => {
    setBusy(true);
    setNote(null);
    try {
      onChanged(await api.changeAccountType(type, needsPassword ? password : undefined));
      setNote({ text: 'Account type changed.', kind: 'success' });
      setPassword('');
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  if (youth && needs.length > 0) {
    return (
      <Card title="Switch to your own account">
        <Text style={body}>
          At {ADULT_ACCOUNT_AGE} you can switch to your own Player, Coach, or Parent account. You'll need {needs.join(' and ')}.
        </Text>
      </Card>
    );
  }

  return (
    <Card title={youth ? 'Switch to your own account' : 'Account type'}>
      {note && <Message text={note.text} kind={note.kind} />}
      {youth && (
        <Text style={body}>
          You can switch to a Player, Coach, or Parent account. Your coaches and parents will still see your stats, but they
          won't manage your account anymore. You can't switch back.
        </Text>
      )}
      <Choice options={ADULT_TYPES} value={type} onChange={setType} />
      {needsPassword && (
        <Field
          label="Choose a password"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          autoComplete="new-password"
          hint="You'll use it with your email or phone to log in."
        />
      )}
      <Button label={youth ? 'Switch account' : 'Save'} onPress={save} busy={busy} disabled={!youth && type === user.type} />
    </Card>
  );
}

function VerifyEmail({ user, onVerified }: { user: ApiUser; onVerified: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState('');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setNote(null);
    try {
      await action();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const send = () =>
    run(async () => {
      await api.verifyEmailStart();
      setSent(true);
      setNote({ text: `We emailed a code to ${user.email}. It expires in 15 minutes.`, kind: 'success' });
    });

  const confirm = () => run(async () => onVerified(await api.verifyEmailConfirm(code)));

  return (
    <Card title="Verify your email">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Confirm that {user.email} is yours, so it can be used to reach you.
      </Text>
      {sent ? (
        <>
          <Field label="Code" value={code} onChangeText={setCode} inputMode="numeric" autoComplete="one-time-code" onSubmitEditing={confirm} />
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button label="Verify" onPress={confirm} busy={busy} />
            <Button label="Send a new code" kind="secondary" onPress={send} />
          </View>
        </>
      ) : (
        <Button label="Email me a code" onPress={send} busy={busy} />
      )}
    </Card>
  );
}

function ChangePassword() {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (next !== repeat) {
      setNote({ text: "The new passwords don't match.", kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      await api.changePassword(current, next);
      setCurrent('');
      setNext('');
      setRepeat('');
      setNote({ text: 'Password changed.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Password">
      {note && <Message text={note.text} kind={note.kind} />}
      <Field label="Current password" value={current} onChangeText={setCurrent} secureTextEntry autoComplete="current-password" />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="New password" value={next} onChangeText={setNext} secureTextEntry autoComplete="new-password" />
        <Field label="Repeat new password" value={repeat} onChangeText={setRepeat} secureTextEntry autoComplete="new-password" onSubmitEditing={save} />
      </View>
      <Button label="Change password" onPress={save} busy={busy} />
    </Card>
  );
}

export function AccountScreen({ user, onUserChanged }: { user: ApiUser; onUserChanged: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [followers, setFollowers] = useState<ApiUser[] | null>(null);

  useEffect(() => {
    api.load().then(
      (res) => setFollowers(res.changes.managers),
      () => setFollowers([]),
    );
  }, []);

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>My account</Text>
      <Profile user={user} onSaved={onUserChanged} />
      <AccountType user={user} onChanged={onUserChanged} />
      {user.email && !user.emailVerified && <VerifyEmail user={user} onVerified={onUserChanged} />}
      {user.claimed && <ChangePassword />}
      {followers && followers.length > 0 && (
        <Card title="Following you">
          <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
            These coaches and parents can see your stats and record for you.
          </Text>
          {followers.map((f) => (
            <Text key={f.id} style={{ color: t.text, fontSize: 16, paddingVertical: 4 }}>
              {fullName(f)} · {TYPE_LABEL[f.type]}
            </Text>
          ))}
        </Card>
      )}
    </View>
  );
}
