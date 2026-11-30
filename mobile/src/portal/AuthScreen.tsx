import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, ApiError, saveToken, type ApiUser, type UserType } from './api';
import { BRAND_NAME, LEGAL_PATHS } from './LegalScreen';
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
}: {
  onSignedIn: (user: ApiUser) => void;
  startWith?: 'login' | 'register';
  email?: string;
  phone?: string;
  type?: UserType;
  intro?: string;
}) {
  const { t } = useTheme();
  const [mode, setMode] = useState(startWith);
  const [identifier, setIdentifier] = useState(initialEmail || initialPhone);
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [type, setType] = useState<UserType>(initialType);
  const [email, setEmail] = useState(initialEmail);
  const [phone, setPhone] = useState(initialPhone);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setError(null);
    setBusy(true);
    try {
      const session =
        mode === 'login'
          ? await api.login(identifier, password)
          : await api.register({ firstName, lastName, type, email, phone, password });
      await saveToken(session.token);
      onSignedIn(session.user);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const switchTo = (next: 'login' | 'register') => {
    setMode(next);
    setError(null);
  };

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
          />
        ) : (
          <>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>I'm a</Text>
            <Choice options={ACCOUNT_TYPES} value={type} onChange={setType} />
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
              <Field label="First name" value={firstName} onChangeText={setFirstName} autoComplete="given-name" />
              <Field label="Last name" value={lastName} onChangeText={setLastName} autoComplete="family-name" />
            </View>
            <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoComplete="email" inputMode="email" />
            <Field
              label="Phone (optional)"
              value={phone}
              onChangeText={setPhone}
              autoComplete="tel"
              inputMode="tel"
              hint={`Either one can be used to log in. By adding a phone number, you agree to receive account texts (codes and notices) from ${BRAND_NAME}. Message frequency varies. Message and data rates may apply. Reply STOP to opt out, HELP for help.`}
            />
          </>
        )}
        <Field
          label="Password"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
          onSubmitEditing={submit}
        />
        {mode === 'register' && (
          <Text style={{ color: t.muted, fontSize: 13, lineHeight: 19, marginBottom: 12 }}>
            By creating an account, you agree to the{' '}
            <Text style={{ color: t.accent }} onPress={() => window.location.assign(LEGAL_PATHS.terms)}>
              Terms of Service
            </Text>{' '}
            and{' '}
            <Text style={{ color: t.accent }} onPress={() => window.location.assign(LEGAL_PATHS.privacy)}>
              Privacy Policy
            </Text>
            .
          </Text>
        )}
        <Button label={mode === 'login' ? 'Log in' : 'Create account'} onPress={submit} busy={busy} />
        <Pressable onPress={() => switchTo(mode === 'login' ? 'register' : 'login')} style={{ marginTop: 16 }}>
          <Text style={{ color: t.accent }}>
            {mode === 'login' ? "Don't have an account? Create one" : 'Already have an account? Log in'}
          </Text>
        </Pressable>
      </Card>
    </View>
  );
}
