import { useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Platform, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  ageOn,
  api,
  ApiError,
  fullName,
  pagePath,
  RELATIONSHIPS,
  showDate,
  toIsoDate,
  typeDate,
  USERNAME_RULES,
  validUsername,
  type ApiLink,
  type ApiUser,
  type Relationship,
  type SyncData,
  type YouthPerson,
} from './api';
import { ProfilePhoto } from './ProfilePhoto';
import { Button, Card, Checkbox, Choice, confirm, copy, Field, Message, NameLink } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Adds a youth, or edits one this user manages. The server links a new youth to whoever added them,
// and emails an invite when the parent email is new.
export function YouthForm({
  youth,
  link,
  isCoach = false,
  isParent = false,
  onSaved,
  onCancel,
}: {
  youth?: ApiUser;
  // When editing, how this user is linked to the youth. Family can change how they're related.
  link?: ApiLink;
  // The adder's account roles. A coach says whether they're the player's coach, family, or both; a parent who
  // isn't a coach is family.
  isCoach?: boolean;
  isParent?: boolean;
  onSaved: (data: SyncData, id: number, note: string | null) => void;
  onCancel?: () => void;
}) {
  const { t } = useTheme();
  const [firstName, setFirstName] = useState(youth?.firstName ?? '');
  const [lastName, setLastName] = useState(youth?.lastName ?? '');
  const [username, setUsername] = useState(youth?.username ?? '');
  const [birthDate, setBirthDate] = useState(youth?.birthDate ? showDate(youth.birthDate) : '');
  const [email, setEmail] = useState(youth?.email ?? '');
  const [phone, setPhone] = useState(youth?.phone ?? '');
  const [parentEmail, setParentEmail] = useState(youth?.parentEmail ?? '');
  const [parentPhone, setParentPhone] = useState(youth?.parentPhone ?? '');
  // A coach starts as just their coach (or family, if they're a parent too); anyone else is family.
  const [asCoach, setAsCoach] = useState(isCoach && !isParent);
  const [asFamily, setAsFamily] = useState(!isCoach || isParent);
  const [relationship, setRelationship] = useState<Relationship>(link?.relationship ?? 'parent');
  const asParent = youth ? link?.role === 'parent' : asFamily;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!firstName.trim()) {
      setError('Enter a first name.');
      return;
    }
    if (username && !validUsername(username)) {
      setError(`Usernames are ${USERNAME_RULES.toLowerCase()}`);
      return;
    }
    setError(null);
    setBusy(true);
    if (!youth && !asCoach && !asFamily) {
      setError("Check whether you're their coach, family, or both.");
      return;
    }
    const isoBirthDate = toIsoDate(birthDate);
    if (!isoBirthDate) {
      setError('Enter the date of birth as MM/DD/YYYY.');
      return;
    }
    const fields = { firstName, lastName, username, birthDate: isoBirthDate, email, phone, parentEmail, parentPhone };
    try {
      let id: number;
      let res;
      if (youth) {
        id = youth.id;
        const relationshipChanged = link && asParent && relationship !== (link.relationship ?? 'parent');
        res = await api.save({
          users: [{ id, type: 'youth', ...fields, updatedAt: Date.now() }],
          ...(relationshipChanged && { links: [{ id: link.id, relationship, updatedAt: Date.now() }] }),
        });
        const rejected = res.rejected.find((r) => (r.type === 'users' && r.id === id) || (r.type === 'links' && r.id === link?.id));
        if (rejected) {
          setError(rejected.reason);
          return;
        }
      } else {
        const roles: ApiLink['role'][] = [...(asCoach ? ['coach' as const] : []), ...(asFamily ? ['parent' as const] : [])];
        id = (await api.addYouth(fields, roles, asParent ? relationship : undefined)).user.id;
        res = await api.load();
      }
      const newParentEmail = parentEmail.trim().toLowerCase();
      const emailed = newParentEmail && newParentEmail !== (youth?.parentEmail ?? '');
      onSaved(res.changes, id, emailed ? `We emailed ${newParentEmail} an invite to follow ${firstName.trim()}.` : null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View>
      <Message text={error} />
      {!youth && isCoach && (
        <View style={{ marginBottom: 12 }}>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>I'm their (check all that apply)</Text>
          <Checkbox checked={asCoach} label="Coach" onPress={() => setAsCoach((v) => !v)} />
          <Checkbox
            checked={asFamily}
            label="Family (parent or guardian)"
            detail="Family can approve their tags and friend requests, sign them up for events, and make login links."
            onPress={() => setAsFamily((v) => !v)}
          />
        </View>
      )}
      {asParent && (
        <View style={{ marginBottom: 12 }}>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>How are you related to them?</Text>
          <Choice options={RELATIONSHIPS} value={relationship} onChange={setRelationship} />
        </View>
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="First name" value={firstName} onChangeText={setFirstName} />
        <Field label="Last name" value={lastName} onChangeText={setLastName} />
        <Field
          label="Date of birth"
          value={birthDate}
          onChangeText={(text) => setBirthDate(typeDate(text))}
          placeholder="MM/DD/YYYY"
          inputMode="numeric"
          hint="At 14 they can switch to their own adult account."
        />
      </View>
      <Field
        label="Username (optional)"
        value={username}
        // Spaces can't be typed; capitals are kept lowercase.
        onChangeText={(text) => setUsername(text.replace(/\s/g, '').toLowerCase())}
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={30}
        placeholder="e.g. sam_lee"
        hint={`Gives them a player page at /player/${username || 'sam_lee'}. ${USERNAME_RULES}`}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field
          label="Player's email (optional)"
          value={email}
          onChangeText={setEmail}
          autoCapitalize="none"
          inputMode="email"
        />
        <Field
          label="Player's phone (optional)"
          value={phone}
          onChangeText={setPhone}
          inputMode="tel"
        />
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field
          label="Parent's email (optional)"
          value={parentEmail}
          onChangeText={setParentEmail}
          autoCapitalize="none"
          inputMode="email"
          hint="We'll email them an invite to follow this player."
        />
        <Field
          label="Parent's phone (optional)"
          value={parentPhone}
          onChangeText={setParentPhone}
          inputMode="tel"
          hint="You can text them an invite after saving."
        />
      </View>
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label={youth ? 'Save changes' : 'Add player'} onPress={save} busy={busy} />
        {onCancel && <Button label="Cancel" kind="secondary" onPress={onCancel} />}
      </View>
    </View>
  );
}

// How someone is linked to a youth, like "Grandparent", "Parent and coach", or "Coach".
function linkText(person: YouthPerson) {
  if (person.role === 'coach') return 'Coach';
  const label = RELATIONSHIPS.find((r) => r.key === person.relationship)?.label ?? 'Parent';
  return person.alsoCoach ? `${label} and coach` : label;
}

// Everyone who follows this youth as family or as their coach, you included, and how to reach them.
function YouthPeople({ people, error }: { people: YouthPerson[] | null; error: string | null }) {
  const { t } = useTheme();
  if (error) return <Message text={error} />;
  if (!people) return <ActivityIndicator style={{ alignSelf: 'flex-start', marginBottom: 10 }} />;
  return (
    <View style={{ gap: 10, marginBottom: 10 }}>
      {people.map((p) => (
        <Text key={p.user.id} selectable style={{ color: t.mutedStrong, lineHeight: 20 }}>
          <NameLink person={p.user} /> · {linkText(p)}
          {p.you && ' (you)'}
          {'\n'}
          {[p.email, p.phone].filter(Boolean).join(' · ') || 'No email or phone.'}
        </Text>
      ))}
    </View>
  );
}

export function ManageYouth({
  youth,
  link,
  onChanged,
}: {
  youth: ApiUser;
  link: ApiLink;
  onChanged: (data: SyncData, note?: string | null) => void;
}) {
  const { t } = useTheme();
  const kid = youth.firstName || 'this player';
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState<{ phone: string; message: string } | null>(null);
  const [loginUrl, setLoginUrl] = useState<string | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [people, setPeople] = useState<YouthPerson[] | null>(null);
  const [peopleError, setPeopleError] = useState<string | null>(null);

  // Loaded again when your own link changes, like editing how you're related.
  useEffect(() => {
    setPeopleError(null);
    api.youthPeople(youth.id).then(
      (res) => setPeople(res.people),
      (e) => setPeopleError(errorText(e)),
    );
  }, [youth.id, link.updatedAt]);

  // Family can always invite a parent and change the youth's profile. A coach only can until the youth has a
  // parent or guardian.
  const familyDecides = link.role === 'parent' || (people !== null && !people.some((p) => p.role === 'parent'));

  const run = async (key: string, action: () => Promise<void>) => {
    setNote(null);
    setBusy(key);
    try {
      await action();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const emailInvite = () =>
    run('email', async () => {
      const res = await api.inviteParent(youth.id, 'email');
      setNote({ text: res.detail ?? 'Invite sent.', kind: 'success' });
    });

  const textInvite = () =>
    run('phone', async () => {
      const res = await api.inviteParent(youth.id, 'phone');
      setText({ phone: res.phone!, message: res.message! });
    });

  const makeLoginLink = () =>
    run('login', async () => {
      setLoginUrl((await api.loginLink(youth.id)).url);
    });

  const remove = async () => {
    if (!(await confirm(`Remove ${fullName(youth)} from your players? Their stats are kept.`, 'Remove'))) return;
    run('remove', async () => {
      const res = await api.save({ links: [{ id: link.id, deleted: true, updatedAt: Date.now() }] });
      onChanged(res.changes);
    });
  };

  const copied = (ok: boolean) => setNote(ok ? { text: 'Copied.', kind: 'success' } : { text: "Couldn't copy. Select the text and copy it instead.", kind: 'error' });

  const sectionTitle = { fontSize: 16, fontWeight: '700' as const, color: t.heading, marginTop: 20, marginBottom: 6 };
  const body = { color: t.mutedStrong, marginBottom: 10, lineHeight: 20 };
  const quote = { backgroundColor: t.background, color: t.text, padding: 12, borderRadius: 8, marginBottom: 10, lineHeight: 20 };

  return (
    <Card>
      {note && <Message text={note.text} kind={note.kind} />}

      <Text style={[sectionTitle, { marginTop: 0 }]}>Profile</Text>
      <ProfilePhoto user={youth} managed canChange={familyDecides} />
      {editing ? (
        <YouthForm
          youth={youth}
          link={link}
          onCancel={() => setEditing(false)}
          onSaved={(data, _id, saveNote) => {
            setEditing(false);
            onChanged(data, saveNote);
          }}
        />
      ) : (
        <>
          {youth.username && (
            <Text style={body}>
              Player page:{' '}
              {/* On the website, a link that opens in a new tab. The app only knows the path, so it's plain text there. */}
              {Platform.OS === 'web' ? (
                <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => Linking.openURL(pagePath('player', youth.username!))}>
                  {pagePath('player', youth.username)}
                </Text>
              ) : (
                <Text selectable>{pagePath('player', youth.username)}</Text>
              )}
            </Text>
          )}
          <Text style={body}>
            {[youth.email, youth.phone].filter(Boolean).join(' · ') || 'No email or phone.'}
            {youth.birthDate && `\nBorn ${showDate(youth.birthDate)} (age ${ageOn(youth.birthDate)})`}
            {'\n'}Parent: {[youth.parentEmail, youth.parentPhone].filter(Boolean).join(' · ') || 'none added'}
          </Text>
          {youth.claimed ? (
            <Text style={body}>{kid} has set up their own account, so only they can change their profile.</Text>
          ) : familyDecides ? (
            <Button label="Edit" kind="secondary" onPress={() => setEditing(true)} />
          ) : (
            people && <Text style={body}>{kid} has a parent or guardian, so only their family can change their profile.</Text>
          )}
        </>
      )}

      <Text style={sectionTitle}>Parents and coaches</Text>
      <YouthPeople people={people} error={peopleError} />

      {/* A youth who runs their own account can't have a parent contact added here, so there'd be nothing to do. */}
      {familyDecides && !(youth.claimed && !youth.parentEmail && !youth.parentPhone) && (
        <>
          <Text style={sectionTitle}>Invite a parent / guardian</Text>
          {!youth.parentEmail && !youth.parentPhone ? (
            <>
              <Text style={body}>Add a parent's email or phone to invite them to follow {kid}.</Text>
              {!editing && <Button label="Add a parent's email or phone" kind="secondary" onPress={() => setEditing(true)} />}
            </>
          ) : (
            <>
              <Text style={body}>Once they accept, they can see {kid}'s stats and manage their account.</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
                {youth.parentEmail && <Button label="Email the invite again" kind="secondary" onPress={emailInvite} busy={busy === 'email'} />}
                {youth.parentPhone && <Button label="Text an invite" kind="secondary" onPress={textInvite} busy={busy === 'phone'} />}
              </View>
              {text && (
                <>
                  <Text style={body}>Send this to {text.phone} from your phone:</Text>
                  <Text selectable style={quote}>
                    {text.message}
                  </Text>
                  <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                    <Button label="Copy message" onPress={() => copy(text.message).then(copied)} />
                    <Button
                      label="Open in Messages"
                      kind="secondary"
                      onPress={() => Linking.openURL(`sms:${text.phone}?&body=${encodeURIComponent(text.message)}`)}
                    />
                  </View>
                </>
              )}
            </>
          )}
        </>
      )}

      {link.role === 'parent' && (
        <>
          <Text style={sectionTitle}>Log {kid} in on their device</Text>
          <Text style={body}>
            Make a one-time link and send it to {kid}. It logs them in to the app, works once, and expires in 7 days.
          </Text>
          <Button label="Make a login link" kind="secondary" onPress={makeLoginLink} busy={busy === 'login'} />
          {loginUrl && (
            <>
              <Text selectable style={[quote, { marginTop: 10 }]}>
                {loginUrl}
              </Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                <Button label="Copy link" onPress={() => copy(loginUrl).then(copied)} />
                {youth.email && (
                  <Button
                    label={`Email to ${kid}`}
                    kind="secondary"
                    onPress={() =>
                      Linking.openURL(
                        `mailto:${youth.email}?subject=${encodeURIComponent('Your EveryGameHQ login')}&body=${encodeURIComponent(
                          `Open this link on your phone to log in to EveryGameHQ:\n${loginUrl}`,
                        )}`,
                      )
                    }
                  />
                )}
              </View>
            </>
          )}
        </>
      )}

      <Text style={sectionTitle}>Remove</Text>
      <Text style={body}>Stop seeing {kid} in your players. Their stats stay on their account.</Text>
      <Button label="Remove from my players" kind="danger" onPress={remove} busy={busy === 'remove'} />
    </Card>
  );
}
