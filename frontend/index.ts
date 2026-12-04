import { Platform } from 'react-native';
import { registerRootComponent } from 'expo';

import App from './App';
import Website from './src/website/Website';

// In a browser this is the parents and coaches website; on phones, the shot tracker.
registerRootComponent(Platform.OS === 'web' ? Website : App);
