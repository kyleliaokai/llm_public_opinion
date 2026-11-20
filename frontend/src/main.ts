import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import { createPinia } from 'pinia'
import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import './theme/tokens.css'
import './theme/element.css'

createApp(App).use(createPinia()).use(router).use(ElementPlus).mount('#app')
