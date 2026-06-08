// frontend/src/api.js

import axios from 'axios';
import Cookies from 'js-cookie'; // 使用 js-cookie 套件 [cite: 47]

// 建立一個 Axios 的實例 [cite: 48]
const apiClient = axios.create({
    //baseURL: 'http://140.135.100.185', // 伺服器 API 基礎路徑
    baseURL: '',
    withCredentials: true,             // 關鍵：允許跨域請求攜帶 cookie
    timeout: 10000,                    // 增加超時設定，提升使用者體驗
});

// 設定請求攔截器 (Request Interceptor) [cite: 52]
// 這會在每一次請求被發送前執行 [cite: 53]
apiClient.interceptors.request.use(
    (config) => {
        // 只在會改變數據的請求方法上附加 CSRF token [cite: 56]
        if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(config.method.toUpperCase())) {
            const csrfToken = Cookies.get('csrftoken'); // 從 cookie 中讀取 token [cite: 57]
            if (csrfToken) {
                config.headers['X-CSRFToken'] = csrfToken; // 設置 CSRF 標頭 [cite: 59]
            }
        }
        return config;
    },
    (error) => {
        // 對請求錯誤做些什麼
        return Promise.reject(error);
    }
);

export default apiClient;
