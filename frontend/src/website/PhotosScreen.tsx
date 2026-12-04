// Photos and videos: upload one and tag people in it, see what you uploaded, and what you and your children are
// tagged in. Anyone can see a photo unless it's deleted or reported. Tags show once the person (or a youth's
// parent) accepts them on their Notifications page.
import { createElement, useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Image, Platform, Text, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';

import { useTheme } from '../theme';
import { api, ApiError, fullName, mediaUrl, type ApiUser, type Media } from './api';
import { Button, Card, Checkbox, confirm, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Picked = { asset: ImagePicker.ImagePickerAsset; kind: 'photo' | 'video' };

// A photo, or a video with controls. The website is the only place that shows these, so video uses the browser's
// own player.
export function MediaView({ media, height = 260 }: { media: Pick<Media, 'kind' | 'fileUrl'>; height?: number }) {
  const { t } = useTheme();
  if (!media.fileUrl) {
    return (
      <View style={{ height: 80, borderRadius: 8, backgroundColor: t.chip, alignItems: 'center', justifyContent: 'center', padding: 12 }}>
        <Text style={{ color: t.muted, textAlign: 'center' }}>Hidden while a report is reviewed.</Text>
      </View>
    );
  }
  const src = mediaUrl(media.fileUrl);
  if (media.kind === 'video' && Platform.OS === 'web') {
    return createElement('video', { src, controls: true, preload: 'metadata', style: { width: '100%', maxHeight: height, borderRadius: 8, background: '#000' } });
  }
  return <Image source={{ uri: src }} resizeMode="contain" style={{ width: '100%', height, borderRadius: 8, backgroundColor: t.chip }} />;
}

const tagLine = (m: Media) =>
  (m.tags ?? [])
    .map((tag) => `${fullName(tag.person)}${tag.status === 'pending' ? ' (waiting)' : tag.status === 'declined' ? ' (declined)' : ''}`)
    .join(', ');

export function PhotosScreen({ user }: { user: ApiUser }) {
  const { t } = useTheme();
  const [data, setData] = useState<{ uploads: Media[]; tagged: Media[] } | null>(null);
  const [people, setPeople] = useState<{ id: number; name: string; isYou: boolean }[]>([]);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [caption, setCaption] = useState('');
  const [tags, setTags] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // The upload whose Tag people list is open.
  const [tagging, setTagging] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const [media, taggable] = await Promise.all([api.media(), api.taggable()]);
      setData(media);
      setPeople(taggable);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, user.id]);

  const run = async (key: string, action: () => Promise<string | null | void>) => {
    setBusy(key);
    setError(null);
    setNote(null);
    try {
      const done = await action();
      if (done) setNote(done);
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const choose = async () => {
    setError(null);
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images', 'videos'], quality: 1 });
    if (result.canceled) return;
    const asset = result.assets[0];
    setPicked({ asset, kind: asset.type === 'video' ? 'video' : 'photo' });
  };

  const upload = () =>
    run('upload', async () => {
      if (!picked) return;
      const form = new FormData();
      const { asset } = picked;
      // In a browser the picker gives a File; on a phone, a file address the upload reads from.
      if (asset.file) form.append('file', asset.file);
      else form.append('file', { uri: asset.uri, name: asset.fileName ?? 'upload', type: asset.mimeType ?? 'application/octet-stream' } as unknown as Blob);
      form.append('caption', caption);
      form.append('tags', tags.join(','));
      await api.uploadMedia(form);
      const asked = tags.filter((id) => id !== user.id).length;
      setPicked(null);
      setCaption('');
      setTags([]);
      return `Uploaded.${asked ? " People you tagged (or their parents) will be asked to accept." : ''}`;
    });

  const remove = async (m: Media) => {
    if (!(await confirm(`Delete this ${m.kind}? It won't show anywhere anymore.`, 'Delete'))) return;
    run(`delete-${m.id}`, async () => {
      await api.deleteMedia(m.id);
      return 'Deleted.';
    });
  };

  const report = async (m: Media) => {
    if (!(await confirm(`Report this ${m.kind} as abuse? It will be hidden while we review it.`, 'Report'))) return;
    run(`report-${m.id}`, async () => (await api.reportMedia(m.id, '')).detail);
  };

  const tagLater = (m: Media, person: { id: number; name: string; isYou: boolean }) =>
    run(`tag-${m.id}-${person.id}`, async () => {
      const saved = await api.tagPerson(m.id, person.id);
      const tag = saved.tags?.find((x) => x.person.id === person.id);
      return tag?.status === 'pending' ? `Tagged ${person.name}. They (or their parent) will be asked to accept.` : `Tagged ${person.isYou ? 'you' : person.name}.`;
    });

  const toggleTag = (id: number) => setTags((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const body = { color: t.mutedStrong, lineHeight: 20 };
  const grid = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, gap: 16 };
  const tile = { flexGrow: 1, flexBasis: 260, maxWidth: 420, gap: 6 };

  return (
    <View style={{ maxWidth: 960, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Photos</Text>
      <Message text={error} />
      <Message text={note} kind="success" />

      <Card title="Upload a photo or video">
        {picked ? (
          <>
            {picked.kind === 'photo' ? (
              <Image source={{ uri: picked.asset.uri }} resizeMode="contain" style={{ width: '100%', height: 220, borderRadius: 8, backgroundColor: t.chip }} />
            ) : Platform.OS === 'web' ? (
              createElement('video', { src: picked.asset.uri, controls: true, style: { width: '100%', maxHeight: 220, borderRadius: 8, background: '#000' } })
            ) : (
              <Text style={body}>Video chosen: {picked.asset.fileName ?? 'video'}</Text>
            )}
            <View style={{ marginTop: 12 }}>
              <Field label="Caption (optional)" value={caption} onChangeText={setCaption} maxLength={500} placeholder="Game winner vs. Lincoln" />
            </View>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Tag people (optional)</Text>
            <Text style={[body, { marginBottom: 6 }]}>You can tag yourself, your children, players you coach, and your friends.</Text>
            {people.map((p) => (
              <Checkbox key={p.id} checked={tags.includes(p.id)} label={p.isYou ? `${p.name} (you)` : p.name} onPress={() => toggleTag(p.id)} />
            ))}
            <View style={{ flexDirection: 'row', gap: 8, marginTop: 12 }}>
              <Button label="Upload" onPress={upload} busy={busy === 'upload'} />
              <Button label="Choose another" kind="secondary" onPress={choose} />
              <Button label="Cancel" kind="secondary" onPress={() => setPicked(null)} />
            </View>
          </>
        ) : (
          <>
            <Text style={[body, { marginBottom: 12 }]}>Photos up to 15 MB and videos up to 100 MB. Anyone with the link can see them.</Text>
            <Button label="Choose a photo or video" onPress={choose} />
          </>
        )}
      </Card>

      {!data ? (
        <ActivityIndicator />
      ) : (
        <>
          <Card title="Your uploads">
            {data.uploads.length === 0 && <Text style={body}>Nothing yet.</Text>}
            <View style={grid}>
              {data.uploads.map((m) => (
                <View key={m.id} style={tile}>
                  <MediaView media={m} />
                  {!!m.caption && <Text style={{ color: t.text }}>{m.caption}</Text>}
                  {!!m.tags?.length && <Text style={{ color: t.muted, fontSize: 13 }}>Tagged: {tagLine(m)}</Text>}
                  {tagging === m.id && (
                    <View style={{ borderTopWidth: 1, borderTopColor: t.grid, paddingTop: 6 }}>
                      {people
                        .filter((p) => !m.tags?.some((x) => x.person.id === p.id))
                        .map((p) => (
                          <View key={p.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 4 }}>
                            <Text style={{ flex: 1, color: t.text }}>{p.isYou ? `${p.name} (you)` : p.name}</Text>
                            <Button label="Tag" kind="secondary" onPress={() => tagLater(m, p)} busy={busy === `tag-${m.id}-${p.id}`} />
                          </View>
                        ))}
                      {people.every((p) => m.tags?.some((x) => x.person.id === p.id)) && (
                        <Text style={{ color: t.muted }}>Everyone you can tag is already tagged.</Text>
                      )}
                    </View>
                  )}
                  <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                    <Button
                      label={tagging === m.id ? 'Done tagging' : 'Tag people'}
                      kind="secondary"
                      onPress={() => setTagging((prev) => (prev === m.id ? null : m.id))}
                    />
                    <Button label="Delete" kind="secondary" onPress={() => remove(m)} busy={busy === `delete-${m.id}`} />
                  </View>
                </View>
              ))}
            </View>
          </Card>

          <Card title="Photos of you and your children">
            {data.tagged.length === 0 && <Text style={body}>When someone tags you or your child and the tag is accepted, it shows here.</Text>}
            <View style={grid}>
              {data.tagged.map((m) => (
                <View key={m.id} style={tile}>
                  <MediaView media={m} />
                  {!!m.caption && <Text style={{ color: t.text }}>{m.caption}</Text>}
                  <Text style={{ color: t.muted, fontSize: 13 }}>
                    From {fullName(m.uploadedBy)}
                    {m.tags?.length ? ` · ${tagLine(m)}` : ''}
                  </Text>
                  <Button label="Report as abuse" kind="secondary" onPress={() => report(m)} busy={busy === `report-${m.id}`} />
                </View>
              ))}
            </View>
          </Card>
        </>
      )}
    </View>
  );
}
