// frontend/src/hooks/useAnnotations.js
// v6: 增加 db_id 以支援後端比對更新
import { useState, useEffect, useMemo, useCallback } from 'react';

const ANNOTATION_LABELS = {
  POLYP: 0,
  TUMOR: 1,
};

export const useAnnotations = (sourceAnnotations = [], canvasSize) => {
  const [annotations, setAnnotations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [isModified, setIsModified] = useState(false);

  useEffect(() => {
    if (canvasSize.width > 1 && Array.isArray(sourceAnnotations)) {
      const transformedAnnotations = sourceAnnotations.map(ann => {
        const source_box = ann.doctor_box || ann.model_box;
        if (!source_box) {
          return null;
        }
        return {
          ...ann,
          // --- ★★★ 核心修改 START ★★★ ---
          id: `ann_${ann.id}`,    // 作為 React 渲染時的唯一 key
          db_id: ann.id,          // 保存原始的資料庫 ID
          // --- ★★★ 核心修改 END ★★★ ---
          x: (source_box.x_center - source_box.width / 2) * canvasSize.width,
          y: (source_box.y_center - source_box.height / 2) * canvasSize.height,
          width: source_box.width * canvasSize.width,
          height: source_box.height * canvasSize.height,
        };
      }).filter(Boolean);

      setAnnotations(transformedAnnotations);
      setSelectedId(null);
      setIsModified(false);
    }
  }, [sourceAnnotations, canvasSize]);

  const addAnnotation = useCallback(() => {
    const newId = `new_${Date.now()}`;
    const newAnn = {
      id: newId,
      // --- ★★★ 核心修改 START ★★★ ---
      db_id: null, // 新增的標記沒有資料庫 ID
      // --- ★★★ 核心修改 END ★★★ ---
      x: canvasSize.width * 0.1,
      y: canvasSize.height * 0.1,
      width: canvasSize.width * 0.2,
      height: canvasSize.height * 0.2,
      class_label: ANNOTATION_LABELS.POLYP,
      source_type: 'doctor_added',
      model_box: null,
    };
    setAnnotations(prev => [...prev, newAnn]);
    setSelectedId(newId);
    setIsModified(true);
  }, [canvasSize]);

  const deleteAnnotation = useCallback((e, idToDelete) => {
    e.stopPropagation();
    setAnnotations(prev => prev.filter(a => a.id !== idToDelete));
    if (annotations.find(a => a.id === idToDelete)) {
      setIsModified(true);
    }
  }, [annotations]);
  
  const deleteAllAnnotations = useCallback(() => {
    if (annotations.length > 0) {
      setAnnotations([]);
      setIsModified(true);
    }
  }, [annotations]);

  const updateAnnotation = useCallback((updatedAnn) => {
    setAnnotations(prev => prev.map(a => (a.id === updatedAnn.id ? updatedAnn : a)));
    setIsModified(true);
  }, []);

  const changeLabel = useCallback((idToChange, newLabel) => {
    setAnnotations(prev =>
      prev.map(ann => (ann.id === idToChange ? { ...ann, class_label: newLabel } : ann))
    );
    setIsModified(true);
  }, []);
  
  const submissionData = useMemo(() => {
    if (canvasSize.width <= 1) return [];
    return annotations.map(ann => ({
      // --- ★★★ 核心修改 START ★★★ ---
      db_id: ann.db_id, // 將 db_id 加入提交的資料中
      // --- ★★★ 核心修改 END ★★★ ---
      class_label: ann.class_label,
      source_type: ann.source_type || 'model_generated',
      model_box: ann.model_box || null,
      doctor_box: {
        x_center: (ann.x + ann.width / 2) / canvasSize.width,
        y_center: (ann.y + ann.height / 2) / canvasSize.height,
        width: ann.width / canvasSize.width,
        height: ann.height / canvasSize.height,
      },
    }));
  }, [annotations, canvasSize]);

  return {
    annotations,
    selectedId,
    setSelectedId,
    addAnnotation,
    deleteAnnotation,
    deleteAllAnnotations,
    updateAnnotation,
    changeLabel,
    submissionData,
    isModified,
  };
};