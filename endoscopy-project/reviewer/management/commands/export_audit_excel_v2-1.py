# endoscopy-project/reviewer/management/commands/export_audit_excel_v2.py

import openpyxl
from pathlib import Path
from datetime import datetime
from openpyxl.styles import Font
from django.core.management.base import BaseCommand, CommandError
from reviewer.models import EndoscopyImage, Annotation

def calculate_iou(boxA, boxB):
    """計算兩個標註框的 IoU (Intersection over Union)"""
    if boxA is None or boxB is None:
        return 0.0

    boxA_x1, boxA_y1 = boxA['x_center'] - boxA['width'] / 2, boxA['y_center'] - boxA['height'] / 2
    boxA_x2, boxA_y2 = boxA['x_center'] + boxA['width'] / 2, boxA['y_center'] + boxA['height'] / 2
    boxB_x1, boxB_y1 = boxB['x_center'] - boxB['width'] / 2, boxB['y_center'] - boxB['height'] / 2
    boxB_x2, boxB_y2 = boxB['x_center'] + boxB['width'] / 2, boxB['y_center'] + boxB['height'] / 2

    inter_x1, inter_y1 = max(boxA_x1, boxB_x1), max(boxA_y1, boxB_y1)
    inter_x2, inter_y2 = min(boxA_x2, boxB_x2), min(boxA_y2, boxB_y2)

    inter_area = max(0, inter_x2 - inter_x1) * max(0, inter_y2 - inter_y1)
    if inter_area == 0:
        return 0.0

    boxA_area, boxB_area = boxA['width'] * boxA['height'], boxB['width'] * boxB['height']
    union_area = boxA_area + boxB_area - inter_area
    return inter_area / union_area

class Command(BaseCommand):
    help = '匯出詳盡的標註審核紀錄與 AI 模型效能分析 Excel 報告，並以當日日期自動命名'

    def add_arguments(self, parser):
        parser.add_argument('output_path', type=str, help='指定匯出的 Excel 檔案要存放的資料夾路徑 (e.g., ~/reports)')
        parser.add_argument('--batch-name', type=str, required=False, help='(可選) 只分析特定批次的資料')
        parser.add_argument('--iou-threshold', type=float, default=0.5, help='(可選) 用於判斷 TP/FP 的 IoU 閾值，預設為 0.5')

    def handle(self, *args, **options):
        output_path_str = options['output_path']
        batch_name = options['batch_name']
        iou_threshold = options['iou_threshold']

        output_path = Path(output_path_str)
        if not output_path.exists():
            self.stdout.write(self.style.WARNING(f"輸出路徑不存在，將自動建立資料夾: {output_path}"))
            output_path.mkdir(parents=True, exist_ok=True)
        elif not output_path.is_dir():
            raise CommandError(f"錯誤：指定的輸出路徑 '{output_path_str}' 已存在但不是一個資料夾。")

        today_str = datetime.now().strftime('%Y-%m-%d')
        filename = f"audit_report_{today_str}.xlsx"
        output_file = output_path / filename
        self.stdout.write(self.style.SUCCESS(f"報告將會儲存至：{output_file}"))

        # --- 1. 查詢基礎資料 ---
        all_annotations = Annotation.objects.select_related('image', 'image__batch').order_by('image__created_at', 'id')
        if batch_name:
            all_annotations = all_annotations.filter(image__batch__name=batch_name)

        if not all_annotations.exists():
            self.stdout.write(self.style.WARNING("找不到任何標註資料可供分析。"))
            return
        
        images_to_process = EndoscopyImage.objects.filter(id__in=all_annotations.values_list('image_id', flat=True).distinct())
        
        # --- [修正 1] 提前定義好所有的 Ground Truth 標註，以解決變數作用域問題 ---
        all_doctor_anns = all_annotations.filter(doctor_box__isnull=False, is_deleted=False)

        # --- 步驟 1.5: 預先計算所有標註的混淆矩陣狀態 ---
        annotation_status = {}
        # --- [新增 2] 初始化 stats 字典中的 tp_ious 列表 ---
        stats = {
            'tp': {'polyp': 0, 'tumor': 0}, 'fp': {'polyp': 0, 'tumor': 0},
            'fn': {'polyp': 0, 'tumor': 0}, 'class_mismatch': {'polyp_as_tumor': 0, 'tumor_as_polyp': 0},
            'total_model_boxes': {'polyp': 0, 'tumor': 0}, 'total_doctor_boxes': {'polyp': 0, 'tumor': 0},
            'tp_ious': []
        }
        self.stdout.write("正在預先計算所有標註的 TP/FP/FN 狀態...")
        
        for image in images_to_process:
            model_anns = list(all_annotations.filter(image=image, source_type=Annotation.SourceTypes.MODEL))
            doctor_anns = list(all_doctor_anns.filter(image=image))

            matches = []
            for m_ann in model_anns:
                for d_ann in doctor_anns:
                    iou = calculate_iou(m_ann.model_box, d_ann.doctor_box)
                    if iou >= iou_threshold:
                        matches.append({'model': m_ann, 'doctor': d_ann, 'iou': iou})
            
            matched_model_ids, matched_doctor_ids = set(), set()
            matches.sort(key=lambda x: x['iou'], reverse=True)
            
            for match in matches:
                m_id, d_id = match['model'].id, match['doctor'].id
                if m_id not in matched_model_ids and d_id not in matched_doctor_ids:
                    matched_model_ids.add(m_id)
                    matched_doctor_ids.add(d_id)
                    
                    if match['model'].class_label == match['doctor'].class_label:
                        annotation_status[m_id] = 'TP (True Positive)'
                        # --- [新增 2] 當匹配為 TP 時，儲存其 IoU 值 ---
                        stats['tp_ious'].append(match['iou'])
                    else:
                        annotation_status[m_id] = 'FP (Class Mismatch)'

            for m_ann in model_anns:
                if m_ann.id not in matched_model_ids:
                    annotation_status[m_ann.id] = 'FP (Detection Error)'

            for d_ann in doctor_anns:
                if d_ann.id not in matched_doctor_ids:
                    annotation_status[d_ann.id] = 'FN (False Negative)'
        
        self.stdout.write("預先計算完成。")

        # --- 2. 建立 Excel 並寫入 Raw Data 工作表 ---
        workbook = openpyxl.Workbook()
        raw_sheet = workbook.active
        raw_sheet.title = "Raw_Annotation_Audit"

        headers = [
            'ImageName', 'BatchName', 'ImageType', 'DoctorFinalDiagnosis', 'AnnotationID',
            'ClassLabel', 'SourceType', 'IsDeletedByDoctor', 'ModelBox_Coordinates',
            'DoctorBox_Coordinates', 'IoU_vs_DoctorBox', 'ConfusionMatrix_Result'
        ]
        raw_sheet.append(headers)

        for ann in all_annotations:
            best_iou = 0.0
            # --- [修正 1] 改為從預先載入的 all_doctor_anns 中篩選，確保能正確計算 IoU ---
            if ann.model_box:
                doc_boxes_for_img = [d for d in all_doctor_anns if d.image_id == ann.image_id]
                for doc_ann in doc_boxes_for_img:
                    # 不再限制同類別才計算，以便觀察所有框的IoU
                    iou = calculate_iou(ann.model_box, doc_ann.doctor_box)
                    if iou > best_iou:
                        best_iou = iou
            
            row = [
                Path(ann.image.original_image.name).name, ann.image.batch.name, ann.image.get_image_type_display(),
                ann.image.get_doctor_diagnosis_display(), ann.id, ann.get_class_label_display(),
                ann.get_source_type_display(), ann.is_deleted,
                f"{ann.model_box['x_center']},{ann.model_box['y_center']},{ann.model_box['width']},{ann.model_box['height']}" if ann.model_box else "N/A",
                f"{ann.doctor_box['x_center']},{ann.doctor_box['y_center']},{ann.doctor_box['width']},{ann.doctor_box['height']}" if ann.doctor_box else "N/A",
                f"{best_iou:.4f}" if best_iou > 0 else "N/A",
                annotation_status.get(ann.id, '-')
            ]
            raw_sheet.append(row)
        self.stdout.write("工作表一：詳細標註審核紀錄... 完成。")

        # --- 3. 計算效能指標 (從預算結果彙總) ---
        doctor_ann_ids = {ann.id for ann in all_doctor_anns}
        for ann in all_doctor_anns:
            stats['total_doctor_boxes']['polyp' if ann.class_label == 0 else 'tumor'] += 1

        for ann in all_annotations.filter(source_type=Annotation.SourceTypes.MODEL):
            stats['total_model_boxes']['polyp' if ann.class_label == 0 else 'tumor'] += 1
            status = annotation_status.get(ann.id)
            label_key = 'polyp' if ann.class_label == 0 else 'tumor'
            
            if status == 'TP (True Positive)':
                stats['tp'][label_key] += 1
            elif status == 'FP (Detection Error)':
                stats['fp'][label_key] += 1
            elif status == 'FP (Class Mismatch)':
                stats['fp'][label_key] += 1
                if label_key == 'polyp': stats['class_mismatch']['polyp_as_tumor'] += 1
                else: stats['class_mismatch']['tumor_as_polyp'] += 1
        
        for ann_id, status in annotation_status.items():
            if status == 'FN (False Negative)' and ann_id in doctor_ann_ids:
                ann = all_doctor_anns.get(id=ann_id)
                label_key = 'polyp' if ann.class_label == 0 else 'tumor'
                stats['fn'][label_key] += 1
        
        self.stdout.write("效能指標計算... 完成。")

        # --- 4. 寫入 Summary 工作表 ---
        summary_sheet = workbook.create_sheet(title="Performance_Summary")
        
        def write_block(sheet, start_row, title, data):
            sheet.cell(row=start_row, column=1, value=title).font = Font(bold=True, size=14)
            r = start_row + 1
            for key, value in data.items():
                sheet.cell(row=r, column=1, value=key)
                sheet.cell(row=r, column=2, value=value)
                r += 1
            return r + 1

        def calc_metrics(tp, fp, fn):
            precision = tp / (tp + fp) if (tp + fp) > 0 else 0
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0
            f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
            return f"{precision:.2%}", f"{recall:.2%}", f"{f1:.4f}"

        polyp_p, polyp_r, polyp_f1 = calc_metrics(stats['tp']['polyp'], stats['fp']['polyp'], stats['fn']['polyp'])
        tumor_p, tumor_r, tumor_f1 = calc_metrics(stats['tp']['tumor'], stats['fp']['tumor'], stats['fn']['tumor'])
        
        # --- [新增 2] 計算平均 IoU ---
        avg_iou = sum(stats['tp_ious']) / len(stats['tp_ious']) if stats['tp_ious'] else 0

        row_cursor = 1
        summary_data = {
            "分析批次": batch_name or "全部", "IoU 閾值": iou_threshold,
            "模型標註總數 (瘜肉)": stats['total_model_boxes']['polyp'], "模型標註總數 (腫瘤)": stats['total_model_boxes']['tumor'],
            "醫師標註總數 (瘜肉)": stats['total_doctor_boxes']['polyp'], "醫師標註總數 (腫瘤)": stats['total_doctor_boxes']['tumor'],
            "匹配框平均 IoU": f"{avg_iou:.4f}",
        }
        row_cursor = write_block(summary_sheet, row_cursor, "總體統計", summary_data)

        # --- [修正 3] 修改混淆矩陣的 FP 呈現方式 ---
        summary_sheet.cell(row=row_cursor, column=1, value="二維混淆矩陣").font = Font(bold=True, size=14)
        summary_sheet.append(["(實際) / (預測)", "預測為瘜肉", "預測為腫瘤", "未檢出 (FN)"])
        summary_sheet.append(["實際為瘜肉", stats['tp']['polyp'], stats['class_mismatch']['polyp_as_tumor'], stats['fn']['polyp']])
        summary_sheet.append(["實際為腫瘤", stats['class_mismatch']['tumor_as_polyp'], stats['tp']['tumor'], stats['fn']['tumor']])
        
        fp_polyp_on_background = stats['fp']['polyp'] - stats['class_mismatch']['tumor_as_polyp']
        fp_tumor_on_background = stats['fp']['tumor'] - stats['class_mismatch']['polyp_as_tumor']
        summary_sheet.append(["背景 (FP)", fp_polyp_on_background, fp_tumor_on_background, "N/A"])
        
        row_cursor += 5

        kpi_data = {
            "瘜肉 精確率 (Precision)": polyp_p, "瘜肉 召回率 (Recall)": polyp_r, "瘜肉 F1-Score": polyp_f1, "---": "---",
            "腫瘤 精確率 (Precision)": tumor_p, "腫瘤 召回率 (Recall)": tumor_r, "腫瘤 F1-Score": tumor_f1,
        }
        write_block(summary_sheet, row_cursor, "各類別關鍵績效指標 (KPIs)", kpi_data)
        self.stdout.write("工作表二：模型效能評估摘要... 完成。")

        # --- 5. 儲存檔案 ---
        try:
            workbook.save(output_file)
            self.stdout.write(self.style.SUCCESS(f"\n報告成功匯出至：{output_file}"))
        except Exception as e:
            raise CommandError(f"儲存 Excel 檔案時發生錯誤: {e}")
