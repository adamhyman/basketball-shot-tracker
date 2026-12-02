// Small building blocks for the website's forms and cards.
import { type ReactNode } from 'react';
import { ActivityIndicator, Alert, Platform, Pressable, Text, TextInput, View, type TextInputProps } from 'react-native';
import * as Clipboard from 'expo-clipboard';

import { useTheme } from '../theme';

export function Card({ children, title }: { children: ReactNode; title?: string }) {
  const { t } = useTheme();
  return (
    <View style={{ backgroundColor: t.surface, borderRadius: 12, padding: 20, borderWidth: 1, borderColor: t.grid }}>
      {title && <Text style={{ fontSize: 18, fontWeight: '700', color: t.heading, marginBottom: 12 }}>{title}</Text>}
      {children}
    </View>
  );
}

export function Field({ label, hint, ...input }: TextInputProps & { label: string; hint?: string }) {
  const { t } = useTheme();
  return (
    // minWidth, not flexBasis: in a column flexBasis sets height, which left big gaps between stacked fields.
    <View style={{ marginBottom: 12, flexGrow: 1, minWidth: 220 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>{label}</Text>
      <TextInput
        placeholderTextColor={t.muted}
        style={{ borderWidth: 1, borderColor: t.border, borderRadius: 8, padding: 10, fontSize: 16, color: t.text, backgroundColor: t.background }}
        {...input}
      />
      {hint && <Text style={{ color: t.muted, fontSize: 13, marginTop: 4 }}>{hint}</Text>}
    </View>
  );
}

export function Button({
  label,
  onPress,
  kind = 'primary',
  busy = false,
  disabled = false,
}: {
  label: string;
  onPress: () => void;
  kind?: 'primary' | 'secondary' | 'danger';
  busy?: boolean;
  disabled?: boolean;
}) {
  const { t } = useTheme();
  const background = { primary: '#1971c2', secondary: t.chip, danger: '#e03131' }[kind];
  const color = kind === 'secondary' ? t.text : '#fff';
  return (
    <Pressable
      onPress={onPress}
      disabled={busy || disabled}
      accessibilityRole="button"
      style={({ hovered, pressed }: { hovered?: boolean; pressed: boolean }) => ({
        backgroundColor: background,
        opacity: disabled ? 0.5 : pressed ? 0.75 : hovered ? 0.9 : 1,
        paddingVertical: 10,
        paddingHorizontal: 16,
        borderRadius: 8,
        alignItems: 'center',
        alignSelf: 'flex-start',
        minWidth: 96,
      })}
    >
      {busy ? <ActivityIndicator color={color} /> : <Text style={{ color, fontWeight: '600', fontSize: 15 }}>{label}</Text>}
    </Pressable>
  );
}

export function Message({ text, kind = 'error' }: { text: string | null; kind?: 'error' | 'success' | 'info' }) {
  const { t } = useTheme();
  if (!text) return null;
  const colors = {
    error: { bg: '#ffe3e3', fg: '#c92a2a' },
    success: { bg: '#d3f9d8', fg: '#2b8a3e' },
    info: { bg: t.chip, fg: t.text },
  }[kind];
  return (
    <Text
      accessibilityRole={kind === 'error' ? 'alert' : undefined}
      style={{ backgroundColor: colors.bg, color: colors.fg, padding: 10, borderRadius: 8, marginBottom: 12 }}
    >
      {text}
    </Text>
  );
}

export function Choice<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { key: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const { styles } = useTheme();
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
      {options.map((o) => (
        <Pressable
          key={o.key}
          onPress={() => onChange(o.key)}
          accessibilityRole="radio"
          accessibilityState={{ selected: value === o.key }}
          style={[styles.chip, value === o.key && styles.chipOn]}
        >
          <Text style={[styles.chipText, value === o.key && styles.chipTextOn]}>{o.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function copy(text: string) {
  if (Platform.OS !== 'web') return Clipboard.setStringAsync(text).catch(() => false);
  return navigator.clipboard?.writeText(text).then(
    () => true,
    () => false,
  ) ?? Promise.resolve(false);
}

// Asks before something can't be undone. Phones have no window.confirm, so they get an alert with buttons.
export function confirm(message: string, action = 'OK') {
  if (Platform.OS === 'web') return Promise.resolve(window.confirm(message));
  return new Promise<boolean>((resolve) =>
    Alert.alert('Are you sure?', message, [
      { text: 'Cancel', style: 'cancel', onPress: () => resolve(false) },
      { text: action, style: 'destructive', onPress: () => resolve(true) },
    ], { cancelable: true, onDismiss: () => resolve(false) }),
  );
}
