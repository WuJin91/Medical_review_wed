// frontend/src/hooks/useCanvasSize.js

import { useState, useEffect } from 'react';

// 自訂 Hook 是一個以 'use' 開頭的函式
export const useCanvasSize = (containerRef, image) => {
  // 1. 將管理 canvasSize 的 state 從主元件移到這裡
  const [canvasSize, setCanvasSize] = useState({ width: 1, height: 1 });

  // 2. 將計算尺寸的 effect 完整地搬移過來
  useEffect(() => {
    const updateSize = () => {
      // 確保 ref.current 和 image 物件都存在
      if (containerRef.current && image) {
        const containerWidth = containerRef.current.offsetWidth;
        const containerHeight = containerRef.current.offsetHeight;
        
        // 核心計算邏輯不變
        const scale = Math.min(containerWidth / image.width, containerHeight / image.height);
        
        // 更新這個 Hook 自己管理的 state
        setCanvasSize({ width: image.width * scale, height: image.height * scale });
      }
    };

    // 首次載入圖片後計算尺寸
    if (image) {
      updateSize();
    }
    
    // 監聽瀏覽器視窗 resize 事件
    window.addEventListener('resize', updateSize);

    // 3. effect 的 cleanup 函式，在元件卸載或 effect 重新執行前移除監聽
    return () => window.removeEventListener('resize', updateSize);

  }, [image, containerRef]); // 4. effect 的依賴項，當 image 或 ref 變動時重新執行

  // 5. 將計算結果回傳給使用它的元件
  return canvasSize;
};