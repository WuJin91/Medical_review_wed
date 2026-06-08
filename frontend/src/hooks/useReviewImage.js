// frontend/src/hooks/useReviewImage.js
import { useState, useEffect, useCallback } from 'react';
import apiClient from '../api';

export const useReviewImage = () => {
  const [currentImage, setCurrentImage] = useState(null);
  const [error, setError] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [progress, setProgress] = useState({ reviewed: 0, total: 0 });
  const [alertMessage, setAlertMessage] = useState(null);

  const fetchProgress = useCallback(async () => {
    try {
      // 修正：移除 API_BASE_URL
      const response = await apiClient.get('/api/images/progress-stats/');
      setProgress(response.data);
    } catch (err) {
      console.error("無法獲取進度:", err);
    }
  }, []);

  const fetchNext = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    setAlertMessage(null);
    try {
      // 修正：移除 API_BASE_URL
      const response = await apiClient.get('/api/images/next-to-review/');
      setCurrentImage(response.data);
      await fetchProgress();
    } catch (err) {
      setError(err.response?.data?.detail || "載入影像失敗，可能已全部審核完畢。");
      setCurrentImage(null);
    } finally {
      setIsLoading(false);
    }
  }, [fetchProgress]);

  const fetchPrevious = useCallback(async (currentImageId) => {
    if (!currentImageId) {
      setError("沒有當前影像ID，無法返回上一張。");
      return;
    }
    setIsLoading(true);
    setError(null);
    setAlertMessage(null);
    try {
      // 修正：移除 API_BASE_URL
      const response = await apiClient.get(`/api/images/${currentImageId}/previous/`);
      setCurrentImage(response.data);
    } catch (err) {
      if (err.response && err.response.status === 404) {
        setAlertMessage(err.response.data.detail);
      } else {
        setError(err.response?.data?.detail || "返回上一張影像失敗。");
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  const submitReview = useCallback(async (imageId, annotations, isModified) => {
    setIsLoading(true);
    setError(null);
    setAlertMessage(null);
    try {
      // 修正：移除 API_BASE_URL
      return await apiClient.post(`/api/images/${imageId}/submit-review/`, {
        annotations: annotations,
        is_modified: isModified, 
      });
    } catch (err) {
      setError("提交失敗，請稍後再試。");
      setIsLoading(false);
      throw err;
    }
  }, []);

  useEffect(() => {
    fetchNext();
  }, [fetchNext]);

  return {
    currentImage,
    error,
    isLoading,
    progress,
    alertMessage,
    clearAlertMessage: () => setAlertMessage(null),
    fetchNext,
    submitReview,
    fetchPrevious,
  };
};
