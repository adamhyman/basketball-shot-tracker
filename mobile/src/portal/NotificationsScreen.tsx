// Your notifications. A coach accepts or denies parents' requests to coach their children here, and the parent
// hears back here.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, ApiError, fullName, type ApiUser, type AppNotification } from './api';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const when = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export function NotificationsScreen({ user, onUnreadChanged }: { user: ApiUser; onUnreadChanged: (count: number) => void }) {
  const { t } = useTheme();
  const [list, setList] = useState<AppNotification[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.notifications();
      setList(res.notifications);
      // Seen now, except requests still waiting for an answer.
      if (res.notifications.some((n) => !n.read)) await api.markNotificationsRead();
      onUnreadChanged((await api.notifications()).unread);
    } catch (e) {
      setError(errorText(e));
    }
  }, [onUnreadChanged]);

  useEffect(() => {
    load();
  }, [load, user.id]);

  const answer = async (n: AppNotification, reply: 'accept' | 'deny') => {
    setBusy(n.id);
    setError(null);
    try {
      await api.answerCoachRequest(n.coachRequest!.id, reply);
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const body = { color: t.text, fontSize: 16, lineHeight: 22 };

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Notifications</Text>
      <Message text={error} />
      <Card>
        {!list ? (
          <ActivityIndicator />
        ) : list.length === 0 ? (
          <Text style={{ color: t.muted }}>Nothing yet.</Text>
        ) : (
          list.map((n, i) => {
            const r = n.coachRequest;
            if (!r) return null;
            const kid = fullName(r.youth);
            return (
              <View key={n.id} style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid, gap: 8 }}>
                {n.kind === 'coach_request' ? (
                  <>
                    <Text style={body}>
                      <Text style={{ fontWeight: '700' }}>{fullName(r.requestedBy)}</Text> asked you to coach their child{' '}
                      <Text style={{ fontWeight: '700' }}>{kid}</Text>.
                    </Text>
                    {r.status === 'pending' ? (
                      <View style={{ flexDirection: 'row', gap: 8 }}>
                        <Button label="Accept" onPress={() => answer(n, 'accept')} busy={busy === n.id} />
                        <Button label="Deny" kind="secondary" onPress={() => answer(n, 'deny')} disabled={busy === n.id} />
                      </View>
                    ) : (
                      <Text style={{ color: r.status === 'accepted' ? '#2b8a3e' : t.muted, fontWeight: '600' }}>
                        {r.status === 'accepted' ? `Accepted. ${r.youth.firstName} is on your Players page.` : 'Denied.'}
                      </Text>
                    )}
                  </>
                ) : (
                  <Text style={body}>
                    <Text style={{ fontWeight: '700' }}>{fullName(r.coach)}</Text>{' '}
                    {r.status === 'accepted' ? 'accepted' : 'turned down'} your request to coach{' '}
                    <Text style={{ fontWeight: '700' }}>{kid}</Text>.
                  </Text>
                )}
                <Text style={{ color: t.muted, fontSize: 13 }}>{when(n.createdAt)}</Text>
              </View>
            );
          })
        )}
      </Card>
    </View>
  );
}
