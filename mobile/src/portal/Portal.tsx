// The parents and coaches website: the Expo app's web build shows this instead of the shot tracker.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, Text, View, useColorScheme } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { DARK_THEME, LIGHT_THEME, ThemeContext } from '../theme';
import { api, restoreSession, saveToken, whenSignedOut, type ApiUser } from './api';
import { AccountScreen } from './AccountScreen';
import { AuthScreen } from './AuthScreen';
import { AvailabilityScreen } from './AvailabilityScreen';
import { Dashboard } from './Dashboard';
import { EventScreen } from './EventScreen';
import { InviteScreen } from './InviteScreen';
import { APP_NAME, BRAND_NAME, LEGAL_PATHS, LegalScreen, legalPageFromUrl, type LegalPage } from './LegalScreen';
import { Button } from './ui';

type Section = 'players' | 'account' | 'availability';

function inviteTokenFromUrl() {
  if (typeof window === 'undefined') return null;
  if (window.location.pathname.replace(/\/+$/, '') !== '/invite') return null;
  return new URLSearchParams(window.location.search).get('token');
}

// An event's sign-up link: /events/123.
function eventIdFromUrl() {
  if (typeof window === 'undefined') return null;
  const m = window.location.pathname.match(/^\/events\/(\d+)\/?$/);
  return m ? Number(m[1]) : null;
}

export default function Portal() {
  const theme = useColorScheme() === 'dark' ? DARK_THEME : LIGHT_THEME;
  const { t } = theme;
  const [user, setUser] = useState<ApiUser | null>(null);
  const [ready, setReady] = useState(false);
  const [inviteToken, setInviteToken] = useState(inviteTokenFromUrl);
  const [view, setView] = useState<Section>('players');
  const [legalPage, setLegalPage] = useState<LegalPage | null>(legalPageFromUrl);
  const [eventId, setEventId] = useState<number | null>(eventIdFromUrl);

  // The legal pages have their own addresses, so they can be linked to and the back button works.
  useEffect(() => {
    const onPop = () => {
      setLegalPage(legalPageFromUrl());
      setEventId(eventIdFromUrl());
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const goTo = (path: string) => {
    window.history.pushState(null, '', path);
    setLegalPage(legalPageFromUrl());
    setEventId(eventIdFromUrl());
    window.scrollTo?.(0, 0);
  };

  const show = (next: Section) => {
    if (legalPage || eventId) goTo('/');
    setView(next);
  };

  useEffect(() => {
    whenSignedOut(() => setUser(null));
    restoreSession().then((u) => {
      setUser(u);
      setReady(true);
    });
  }, []);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    document.title = legalPage === 'privacy' ? `Privacy Policy · ${APP_NAME}` : legalPage === 'terms' ? `Terms of Service · ${APP_NAME}` : APP_NAME;
  }, [legalPage]);

  const logOut = async () => {
    await api.logout().catch(() => {});
    await saveToken(null);
    setUser(null);
    setView('players');
  };

  const inviteDone = () => {
    window.history.replaceState(null, '', '/');
    setInviteToken(null);
  };

  let page;
  if (legalPage) page = <LegalScreen page={legalPage} />;
  else if (!ready) page = <ActivityIndicator size="large" style={{ marginTop: 48 }} />;
  else if (eventId) page = <EventScreen eventId={eventId} user={user} onSignedIn={setUser} />;
  else if (inviteToken) page = <InviteScreen token={inviteToken} user={user} onSignedIn={setUser} onDone={inviteDone} />;
  else if (!user) page = <AuthScreen onSignedIn={setUser} />;
  else if (view === 'account') page = <AccountScreen user={user} onUserChanged={setUser} />;
  else if (view === 'availability' && user.type === 'coach') page = <AvailabilityScreen />;
  else page = <Dashboard key={user.id} user={user} />;

  const navLink = (key: typeof view, label: string) => (
    <Pressable
      onPress={() => show(key)}
      accessibilityRole="link"
      accessibilityState={{ selected: !legalPage && !eventId && view === key }}
      style={{
        paddingVertical: 6,
        borderBottomWidth: 2,
        borderBottomColor: !legalPage && !eventId && view === key ? t.accent : 'transparent',
      }}
    >
      <Text style={{ color: !legalPage && !eventId && view === key ? t.heading : t.mutedStrong, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  );

  return (
    <ThemeContext.Provider value={theme}>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <SafeAreaProvider>
          <View style={{ flex: 1, backgroundColor: t.background }}>
            <View
              style={{
                flexDirection: 'row',
                flexWrap: 'wrap',
                gap: 8,
                alignItems: 'center',
                justifyContent: 'space-between',
                paddingHorizontal: 16,
                paddingVertical: 12,
                backgroundColor: t.surface,
                borderBottomWidth: 1,
                borderBottomColor: t.grid,
              }}
            >
              <Pressable onPress={() => show('players')} accessibilityRole="link">
                <Text style={{ fontSize: 20, fontWeight: '800', color: t.heading }}>
                  <Text style={{ color: '#e8590c' }}>●</Text> {APP_NAME}
                </Text>
              </Pressable>
              {user && !inviteToken && (
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 16 }}>
                  {navLink('players', 'Players')}
                  {user.type === 'coach' && navLink('availability', 'Schedule')}
                  {navLink('account', 'My account')}
                  <Button label="Log out" kind="secondary" onPress={logOut} />
                </View>
              )}
            </View>
            <ScrollView contentContainerStyle={{ padding: 16, paddingVertical: 24, maxWidth: 1120, width: '100%', alignSelf: 'center' }}>
              {page}
              <View
                style={{
                  flexDirection: 'row',
                  flexWrap: 'wrap',
                  justifyContent: 'center',
                  gap: 16,
                  marginTop: 48,
                  paddingTop: 16,
                  borderTopWidth: 1,
                  borderTopColor: t.grid,
                }}
              >
                <Text style={{ color: t.muted }}>© 2026 {BRAND_NAME}</Text>
                <Pressable onPress={() => goTo(LEGAL_PATHS.privacy)} accessibilityRole="link">
                  <Text style={{ color: t.accent }}>Privacy Policy</Text>
                </Pressable>
                <Pressable onPress={() => goTo(LEGAL_PATHS.terms)} accessibilityRole="link">
                  <Text style={{ color: t.accent }}>Terms of Service</Text>
                </Pressable>
              </View>
            </ScrollView>
          </View>
        </SafeAreaProvider>
      </GestureHandlerRootView>
    </ThemeContext.Provider>
  );
}
