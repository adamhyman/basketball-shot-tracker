// The parents and coaches website: the Expo app's web build shows this instead of the shot tracker.
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, Text, View, useColorScheme } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { DARK_THEME, LIGHT_THEME, ThemeContext } from '../theme';
import { api, fullName, loadToken, saveToken, whenSignedOut, type ApiUser } from './api';
import { AuthScreen } from './AuthScreen';
import { Dashboard } from './Dashboard';
import { InviteScreen } from './InviteScreen';
import { Button } from './ui';

function inviteTokenFromUrl() {
  if (typeof window === 'undefined') return null;
  if (window.location.pathname.replace(/\/+$/, '') !== '/invite') return null;
  return new URLSearchParams(window.location.search).get('token');
}

export default function Portal() {
  const theme = useColorScheme() === 'dark' ? DARK_THEME : LIGHT_THEME;
  const { t } = theme;
  const [user, setUser] = useState<ApiUser | null>(null);
  const [ready, setReady] = useState(false);
  const [inviteToken, setInviteToken] = useState(inviteTokenFromUrl);

  useEffect(() => {
    whenSignedOut(() => setUser(null));
    (async () => {
      if (await loadToken()) {
        try {
          setUser(await api.me());
        } catch {
          // A rejected token is cleared by the API client; otherwise the server is unreachable, so log in again.
        }
      }
      setReady(true);
    })();
  }, []);

  useEffect(() => {
    if (typeof document !== 'undefined') document.title = 'Shot Tracker';
  }, []);

  const logOut = async () => {
    await api.logout().catch(() => {});
    await saveToken(null);
    setUser(null);
  };

  const inviteDone = () => {
    window.history.replaceState(null, '', '/');
    setInviteToken(null);
  };

  let page;
  if (!ready) page = <ActivityIndicator size="large" style={{ marginTop: 48 }} />;
  else if (inviteToken) page = <InviteScreen token={inviteToken} user={user} onSignedIn={setUser} onDone={inviteDone} />;
  else if (!user) page = <AuthScreen onSignedIn={setUser} />;
  else page = <Dashboard key={user.id} user={user} />;

  return (
    <ThemeContext.Provider value={theme}>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <SafeAreaProvider>
          <View style={{ flex: 1, backgroundColor: t.background }}>
            <View
              style={{
                flexDirection: 'row',
                alignItems: 'center',
                justifyContent: 'space-between',
                paddingHorizontal: 16,
                paddingVertical: 12,
                backgroundColor: t.surface,
                borderBottomWidth: 1,
                borderBottomColor: t.grid,
              }}
            >
              <Text style={{ fontSize: 20, fontWeight: '800', color: t.heading }}>
                <Text style={{ color: '#e8590c' }}>●</Text> Shot Tracker
              </Text>
              {user && (
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
                  <Text style={{ color: t.mutedStrong }} numberOfLines={1}>
                    {fullName(user)}
                  </Text>
                  <Button label="Log out" kind="secondary" onPress={logOut} />
                </View>
              )}
            </View>
            <ScrollView contentContainerStyle={{ padding: 16, paddingVertical: 24, maxWidth: 1120, width: '100%', alignSelf: 'center' }}>
              {page}
            </ScrollView>
          </View>
        </SafeAreaProvider>
      </GestureHandlerRootView>
    </ThemeContext.Provider>
  );
}
