// A profile picture: your own on My account, or a youth player's you manage. Shrunk to a small JPEG before upload.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, Platform, Text, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';

import { useTheme } from '../theme';
import { api, type ApiUser } from './api';
import { Button, confirm, Message } from './ui';

const SIZE = 96;

async function pickPhoto(source: 'camera' | 'library') {
  if (source === 'camera' && !(await ImagePicker.requestCameraPermissionsAsync()).granted) {
    throw new Error("EveryGameHQ can't use the camera. You can allow it in your phone's Settings.");
  }
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], allowsEditing: true, aspect: [1, 1], quality: 1 };
  const result = source === 'camera' ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
  if (result.canceled) return null;
  // Phone photos are several megabytes; 400 pixels wide is plenty for a profile picture.
  const image = await ImageManipulator.manipulate(result.assets[0].uri).resize({ width: 400 }).renderAsync();
  const saved = await image.saveAsync({ format: SaveFormat.JPEG, compress: 0.8, base64: true });
  return `data:image/jpeg;base64,${saved.base64}`;
}

// canChange is false when someone can see a youth's photo but not change it, like a coach once the youth has a
// parent or guardian.
export function ProfilePhoto({ user, managed = false, canChange = true }: { user: ApiUser; managed?: boolean; canChange?: boolean }) {
  const { t } = useTheme();
  const [photo, setPhoto] = useState<string | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Someone else's photo is asked for by id; your own isn't.
  const userId = managed ? user.id : undefined;

  useEffect(() => {
    api.photo(userId).then((res) => setPhoto(res.photo), () => setPhoto(null));
  }, [userId]);

  const run = async (action: () => Promise<{ photo: string | null } | null>) => {
    setError(null);
    setBusy(true);
    try {
      const res = await action();
      if (res) setPhoto(res.photo);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const change = (source: 'camera' | 'library') =>
    run(async () => {
      const picked = await pickPhoto(source);
      return picked ? api.setPhoto(picked, userId) : null;
    });

  const remove = async () => {
    const whose = !managed ? 'your' : user.firstName ? `${user.firstName}'s` : 'their';
    if (await confirm(`Remove ${whose} profile picture?`, 'Remove')) run(() => api.removePhoto(userId));
  };

  const initials = `${user.firstName.charAt(0)}${user.lastName.charAt(0)}`.toUpperCase() || '?';

  return (
    <View style={{ marginBottom: 12 }}>
      <Message text={error} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 16 }}>
        <View
          style={{
            width: SIZE,
            height: SIZE,
            borderRadius: SIZE / 2,
            overflow: 'hidden',
            backgroundColor: t.chip,
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {photo === undefined || busy ? (
            <ActivityIndicator />
          ) : photo ? (
            <Image source={{ uri: photo }} style={{ width: SIZE, height: SIZE }} resizeMode="cover" accessibilityLabel={managed ? `${user.firstName}'s profile picture` : 'Your profile picture'} />
          ) : (
            <Text style={{ fontSize: 32, fontWeight: '700', color: t.mutedStrong }}>{initials}</Text>
          )}
        </View>
        {canChange && (
          <View style={{ gap: 8 }}>
            {/* The camera only works in the app. */}
            {Platform.OS !== 'web' && <Button label="Take photo" kind="secondary" onPress={() => change('camera')} disabled={busy} />}
            <Button label={photo ? 'Choose a new photo' : 'Choose photo'} kind="secondary" onPress={() => change('library')} disabled={busy} />
            {photo && <Button label="Remove photo" kind="secondary" onPress={remove} disabled={busy} />}
          </View>
        )}
      </View>
    </View>
  );
}
