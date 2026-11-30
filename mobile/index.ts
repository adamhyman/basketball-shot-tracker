import { Platform } from 'react-native';
import { registerRootComponent } from 'expo';

import App from './App';
import Portal from './src/portal/Portal';

// In a browser this is the parents and coaches website; on phones, the shot tracker.
registerRootComponent(Platform.OS === 'web' ? Portal : App);
