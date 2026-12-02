// Logging in and signing up, without passwords: enter your email or phone, then the 6-digit code sent to it.
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, ApiError, saveToken, TEST_LOGIN, type ApiUser, type UserType } from './api';
import { BRAND_NAME, LEGAL_PATHS, type LegalPage } from './LegalScreen';
import { Button, Card, Choice, Field, Message } from './ui';

const ACCOUNT_TYPES: { key: UserType; label: string }[] = [
  { key: 'parent', label: 'Parent' },
  { key: 'coach', label: 'Coach' },
  { key: 'player', label: 'Player' },
];

export function AuthScreen({
  onSignedIn,
  startWith = 'login',
  email: initialEmail = '',
  phone: initialPhone = '',
  type: initialType = 'parent',
  intro,
  // The website goes to the page's address; the app has no addresses, so it shows the page itself.
  openLegal = (page) => window.location.assign(LEGAL_PATHS[page]),
}: {
  onSignedIn: (user: ApiUser) => void;
  startWith?: 'login' | 'register';
  email?: string;
  phone?: string;
  type?: UserType;
  intro?: string;
  openLegal?: (page: LegalPage) => void;
}) {
  const { t } = useTheme();
  const [mode, setMode] = useState(startWith);
  // While developing, filled in with the test account, for logging back in after logging out.
  const testLogin = !initialEmail && !initialPhone ? TEST_LOGIN : null;
  const [identifier, setIdentifier] = useState(initialEmail || initialPhone || testLogin?.identifier || '');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [type, setType] = useState<UserType>(initialType);
  const [email, setEmail] = useState(initialEmail);
  const [phone, setPhone] = useState(initialPhone);
  // Where the code went, once one has been sent.
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setError(null);
    setBusy(true);
    try {
      await action();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const sendCode = () =>
    run(async () => {
      if (mode === 'register') {
        const res = await api.register({ firstName, lastName, type, email, phone });
        setSentTo(res.identifier);
        setNote(res.detail);
      } else {
        setNote((await api.requestCode(identifier)).detail);
        setSentTo(identifier.trim());
      }
      setCode(testLogin && identifier.trim() === testLogin.identifier ? testLogin.code : '');
    });

  const verify = () =>
    run(async () => {
      const session = await api.verifyCode(sentTo!, code);
      await saveToken(session.token);
      onSignedIn(session.user);
    });

  const resend = () =>
    run(async () => {
      setNote((await api.requestCode(sentTo!)).detail);
    });

  const startOver = (next: 'login' | 'register' = mode) => {
    setMode(next);
    setSentTo(null);
    setCode('');
    setNote(null);
    setError(null);
  };

  if (sentTo) {
    return (
      <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
        <Card title="Enter your code">
          {note && <Message kind="info" text={note} />}
          <Message text={error} />
          <Field
            label="6-digit code"
            value={code}
            onChangeText={(text) => setCode(text.replace(/\D/g, '').slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
            textContentType="oneTimeCode"
            autoFocus
            onSubmitEditing={verify}
            hint="It can take a minute to arrive. Check your spam folder if you don't see it."
          />
          <Button label={mode === 'login' ? 'Log in' : 'Finish signing up'} onPress={verify} busy={busy} disabled={code.length !== 6} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16, marginTop: 16 }}>
            <Pressable onPress={resend} disabled={busy}>
              <Text style={{ color: t.accent }}>Send a new code</Text>
            </Pressable>
            <Pressable onPress={() => startOver()}>
              <Text style={{ color: t.accent }}>Use a different {mode === 'login' ? 'email or phone' : 'address'}</Text>
            </Pressable>
          </View>
        </Card>
      </View>
    );
  }

  return (
    <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
      <Card title={mode === 'login' ? 'Log in' : 'Create an account'}>
        {intro && <Message kind="info" text={intro} />}
        <Message text={error} />
        {mode === 'login' ? (
          <Field
            label="Email or phone"
            value={identifier}
            onChangeText={setIdentifier}
            autoCapitalize="none"
            autoComplete="username"
            inputMode="email"
            onSubmitEditing={sendCode}
            hint="We'll send you a code to log in. No password needed."
          />
        ) : (
          <>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>I'm a</Text>
            <Choice options={ACCOUNT_TYPES} value={type} onChange={setType} />
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
              <Field label="First name" value={firstName} onChangeText={setFirstName} autoComplete="given-name" />
              <Field label="Last name" value={lastName} onChangeText={setLastName} autoComplete="family-name" />
            </View>
            <Field
              label="Email"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              autoComplete="email"
              inputMode="email"
              hint="We'll send a code here to finish signing up, and each time you log in."
            />
            <Field
              label="Phone (optional)"
              value={phone}
              onChangeText={setPhone}
              autoComplete="tel"
              inputMode="tel"
              hint={`Either one can be used to log in. By adding a phone number, you agree to receive account texts (codes and notices) from ${BRAND_NAME}. Message frequency varies. Message and data rates may apply. Reply STOP to opt out, HELP for help.`}
            />
            <Text style={{ color: t.muted, fontSize: 13, lineHeight: 19, marginBottom: 12 }}>
              By creating an account, you agree to the{' '}
              <Text style={{ color: t.accent }} onPress={() => openLegal('terms')}>
                Terms of Service
              </Text>{' '}
              and{' '}
              <Text style={{ color: t.accent }} onPress={() => openLegal('privacy')}>
                Privacy Policy
              </Text>
              .
            </Text>
          </>
        )}
        <Button label="Send me a code" onPress={sendCode} busy={busy} />
        <Pressable onPress={() => startOver(mode === 'login' ? 'register' : 'login')} style={{ marginTop: 16 }}>
          <Text style={{ color: t.accent }}>
            {mode === 'login' ? "Don't have an account? Create one" : 'Already have an account? Log in'}
          </Text>
        </Pressable>
      </Card>
    </View>
  );
}
