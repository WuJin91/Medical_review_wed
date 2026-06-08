// frontend/src/App.jsx
// v4: 將「已是第一張」的提示改為彈出視窗

import React, { useRef } from 'react';
import { Stage, Layer, Image as KonvaImage, Rect, Transformer } from 'react-konva';
import useImage from 'use-image';

import { useCanvasSize } from './hooks/useCanvasSize';
import { useReviewImage } from './hooks/useReviewImage';
import { useAnnotations } from './hooks/useAnnotations';

import './App.css';

// 彈出式提示視窗元件
const AlertModal = ({ message, onClose }) => {
  if (!message) {
    return null;
  }

  return (
    <div className="alert-overlay" onClick={onClose}>
      <div className="alert-modal" onClick={(e) => e.stopPropagation()}>
        <p>{message}</p>
        <button className="alert-close-btn" onClick={onClose}>關閉</button>
      </div>
    </div>
  );
};

const ANNOTATION_LABELS = {
  POLYP: 0,
  TUMOR: 1,
};
const ANNOTATION_COLORS = {
  [ANNOTATION_LABELS.POLYP]: 'rgb(59, 102, 210)',
  [ANNOTATION_LABELS.TUMOR]: 'rgb(255, 94, 0)',
};

const AnnotationBox = ({ shapeProps, isSelected, onSelect, onChange }) => {
  const shapeRef = useRef();
  const trRef = useRef();
  React.useEffect(() => {
    if (isSelected) {
      trRef.current.nodes([shapeRef.current]);
      trRef.current.getLayer()?.batchDraw();
    }
  }, [isSelected]);

  return (
    <>
      <Rect
        onClick={onSelect} onTap={onSelect} ref={shapeRef}
        {...shapeProps} draggable
        onDragEnd={(e) => onChange({ ...shapeProps, x: e.target.x(), y: e.target.y() })}
        onTransformEnd={() => {
          const node = shapeRef.current;
          const scaleX = node.scaleX(); const scaleY = node.scaleY();
          node.scaleX(1); node.scaleY(1);
          onChange({
            ...shapeProps, x: node.x(), y: node.y(),
            width: Math.max(5, node.width() * scaleX),
            height: Math.max(5, node.height() * scaleY),
          });
        }}
      />
      {isSelected && (
        <Transformer ref={trRef} boundBoxFunc={(oldBox, newBox) => (newBox.width < 5 || newBox.height < 5 ? oldBox : newBox)} />
      )}
    </>
  );
};

function ReviewInterface() {
  const { 
    currentImage, error, isLoading, progress, alertMessage, 
    clearAlertMessage, submitReview, fetchNext, fetchPrevious 
  } = useReviewImage();
  
  const [yoloImg] = useImage(currentImage?.yolo_output_image_url);
  const interactiveContainerRef = useRef(null);
  const canvasSize = useCanvasSize(interactiveContainerRef, yoloImg);
  const {
    annotations, selectedId, setSelectedId, addAnnotation,
    deleteAnnotation, deleteAllAnnotations, updateAnnotation, changeLabel,
    submissionData, isModified // 取得 isModified 狀態
  } = useAnnotations(currentImage?.annotations, canvasSize);

  const handleSubmit = () => {
    if (currentImage) {
      // 將 isModified 傳入 submitReview
      submitReview(currentImage.id, submissionData, isModified)
        .then(() => fetchNext())
        .catch(err => console.error("提交或獲取下一張圖片時發生錯誤:", err));
    }
  };

  if (error) return <div className="app-container"><p className="error-message">{error}</p></div>;
  if (!currentImage && isLoading) return <div className="app-container"><p>載入中...</p></div>;
  if (!currentImage) return <div className="app-container"><p className="error-message">沒有可審核的影像。</p></div>;

  return (
    <div className="app-container">
      {/* 將 AlertModal 放在這裡，讓它可以覆蓋在整個 app 之上 */}
      <AlertModal message={alertMessage} onClose={clearAlertMessage} />

      <div className="top-area">
        <div className="card image-card">
          <div className="card-header"><h3>原始影像</h3><span className="tag">{currentImage.image_type_display}</span></div>
          <div className="image-wrapper"><img src={currentImage.original_image_url} alt="Original" /></div>
        </div>
        <div className="card image-card">
          <div className="card-header"><h3>辨識影像</h3><span className="tag">{currentImage.image_type_display}</span></div>
          <div className="image-wrapper" ref={interactiveContainerRef}>
            <Stage width={canvasSize.width} height={canvasSize.height}>
              <Layer>
                <KonvaImage image={yoloImg} width={canvasSize.width} height={canvasSize.height} />
                {annotations.map((ann) => (
                  <AnnotationBox
                    key={ann.id}
                    isSelected={ann.id === selectedId}
                    onSelect={() => setSelectedId(ann.id)}
                    onChange={(newAttrs) => updateAnnotation(newAttrs)}
                    shapeProps={{ ...ann, stroke: ANNOTATION_COLORS[ann.class_label], strokeWidth: 2 }}
                  />
                ))}
              </Layer>
            </Stage>
          </div>
        </div>
      </div>

      <div className="bottom-area">
        <div className="card controls-card annotation-panel">
          <div className="annotation-header">
            <h3>標記資訊</h3>
            {annotations.length > 0 && (
              <button className="btn-delete-all" onClick={deleteAllAnnotations}>全部刪除 ✕</button>
            )}
          </div>
          <div className="annotation-list">
            {annotations.map((ann, i) => (
              <div key={ann.id} className={`annotation-item ${ann.id === selectedId ? 'selected' : ''}`} onClick={() => setSelectedId(ann.id)}>
                <span>標記 {i + 1}</span>
                <div className="label-buttons">
                  <button
                    className={`btn-label ${ann.class_label === ANNOTATION_LABELS.POLYP ? 'active polyp' : ''}`}
                    onClick={(e) => { e.stopPropagation(); changeLabel(ann.id, ANNOTATION_LABELS.POLYP); }}
                  >瘜肉</button>
                  <button
                    className={`btn-label ${ann.class_label === ANNOTATION_LABELS.TUMOR ? 'active tumor' : ''}`}
                    onClick={(e) => { e.stopPropagation(); changeLabel(ann.id, ANNOTATION_LABELS.TUMOR); }}
                  >腫瘤</button>
                </div>
                <button className="btn-icon btn-delete" onClick={(e) => deleteAnnotation(e, ann.id)}>✕</button>
              </div>
            ))}
          </div>
          <button className="btn-add-annotation" onClick={addAnnotation}>+ 新增標記框</button>
        </div>
        <div className="card controls-card diagnosis-panel">
          <div className="progress-indicator">
            審核進度：{progress.reviewed} / {progress.total}
          </div>
          <div className="action-buttons-stacked">
            <button
              className="btn-action btn-secondary"
              onClick={() => fetchPrevious(currentImage.id)}
              disabled={isLoading || progress.reviewed === 0}
            >
              上一張
            </button>
            <button className="btn-action btn-primary" onClick={handleSubmit} disabled={isLoading}>
              {isLoading ? '處理中...' : '儲存並下一張'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function App() {
  return <ReviewInterface />;
}

export default App;
