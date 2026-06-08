# endoscopy-project/reviewer/management/commands/export_audit_excel_v3.py(using code)

import os
import openpyxl
import numpy as np
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from openpyxl.styles import Font, Alignment
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from reviewer.models import EndoscopyImage, Annotation

def calculate_iou(boxA, boxB):
    if boxA is None or boxB is None: return 0.0
    boxA_x1, boxA_y1 = boxA['x_center'] - boxA['width'] / 2, boxA['y_center'] - boxA['height'] / 2
    boxA_x2, boxA_y2 = boxA['x_center'] + boxA['width'] / 2, boxA['y_center'] + boxA['height'] / 2
    boxB_x1, boxB_y1 = boxB['x_center'] - boxB['width'] / 2, boxB['y_center'] - boxB['height'] / 2
    boxB_x2, boxB_y2 = boxB['x_center'] + boxB['width'] / 2, boxB['y_center'] + boxB['height'] / 2
    inter_x1, inter_y1 = max(boxA_x1, boxB_x1), max(boxA_y1, boxB_y1)
    inter_x2, inter_y2 = min(boxA_x2, boxB_x2), min(boxA_y2, boxB_y2)
    inter_area = max(0, inter_x2 - inter_x1) * max(0, inter_y2 - inter_y1)
    if inter_area == 0: return 0.0
    boxA_area, boxB_area = boxA['width'] * boxA['height'], boxB['width'] * boxB['height']
    union_area = boxA_area + boxB_area - inter_area
    return inter_area / union_area

def calc_metrics(tp, fp, fn):
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0
    f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
    return f"{precision:.2%}", f"{recall:.2%}", f"{f1:.4f}"

class Command(BaseCommand):
    help = '匯出 V3 進階版 AI 模型效能分析 Excel 報告'

    def add_arguments(self, parser):
        parser.add_argument('output_path', type=str, help='指定匯出的 Excel 檔案要存放的資料夾路徑')
        parser.add_argument('--batch-name', type=str, required=False, help='(可選) 只分析特定批次的資料')
        parser.add_argument('--iou-threshold', type=float, default=0.5, help='(可選) IoU 閾值，預設為 0.5')

    def handle(self, *args, **options):
        output_path = Path(options['output_path'])
        output_path.mkdir(parents=True, exist_ok=True)
        today_str = datetime.now().strftime('%Y-%m-%d')
        filename = f"audit_report_{today_str}_v3.xlsx"
        output_file = output_path / filename
        self.stdout.write(self.style.SUCCESS(f"報告將會儲存至：{output_file}"))

        all_annotations = Annotation.objects.select_related('image', 'image__batch').order_by('image__created_at', 'id')
        if options['batch_name']:
            all_annotations = all_annotations.filter(image__batch__name=options['batch_name'])
        if not all_annotations.exists():
            self.stdout.write(self.style.WARNING("找不到任何標註資料可供分析。"))
            return
        
        images_to_process = EndoscopyImage.objects.filter(id__in=all_annotations.values_list('image_id', flat=True).distinct())
        all_doctor_anns = all_annotations.filter(doctor_box__isnull=False, is_deleted=False)

        annotation_status = {}
        annotation_details = {}
        stats = defaultdict(int)
        stats['tp_ious'] = []
        
        self.stdout.write("正在預先計算所有標註的狀態...")
        for image in images_to_process:
            model_anns = list(all_annotations.filter(image=image, source_type=Annotation.SourceTypes.MODEL))
            doctor_anns = list(all_doctor_anns.filter(image=image))
            matches = []
            for m_ann in model_anns:
                for d_ann in doctor_anns:
                    iou = calculate_iou(m_ann.model_box, d_ann.doctor_box)
                    if iou >= options['iou_threshold']:
                        matches.append({'model': m_ann, 'doctor': d_ann, 'iou': iou})
            
            matched_model_ids, matched_doctor_ids = set(), set()
            matches.sort(key=lambda x: x['iou'], reverse=True)
            
            for match in matches:
                m, d, iou = match['model'], match['doctor'], match['iou']
                if m.id not in matched_model_ids and d.id not in matched_doctor_ids:
                    matched_model_ids.add(m.id)
                    matched_doctor_ids.add(d.id)
                    if m.class_label == d.class_label:
                        annotation_status[m.id] = 'TP (True Positive)'
                        stats['tp_ious'].append(iou)
                    else:
                        annotation_status[m.id] = 'FP (Class Mismatch)'

            for m_ann in model_anns:
                if m_ann.id not in matched_model_ids:
                    annotation_status[m_ann.id] = 'FP (Detection Error)'
                    area = m_ann.model_box['width'] * m_ann.model_box['height']
                    annotation_details[m_ann.id] = {'area': f"{area:.4f}"}

            for d_ann in doctor_anns:
                if d_ann.id not in matched_doctor_ids:
                    annotation_status[d_ann.id] = 'FN (False Negative)'
                    area = d_ann.doctor_box['width'] * d_ann.doctor_box['height']
                    annotation_details[d_ann.id] = {'area': f"{area:.4f}"}
        
        self.stdout.write("預先計算完成。")

        workbook = openpyxl.Workbook()
        raw_sheet = workbook.active
        raw_sheet.title = "Raw_Annotation_Audit"
        # --- [修正] 將座標資訊欄位加回 ---
        headers = [
            'ImageName', 'BatchName', 'ImageType', 'DoctorFinalDiagnosis', 'AnnotationID',
            'ClassLabel', 'SourceType', 'IsDeletedByDoctor', 
            'ModelBox_Coordinates', 'DoctorBox_Coordinates', 'IoU_vs_DoctorBox',
            'ConfusionMatrix_Result', 'Bbox_Area', 'ImagePath'
        ]
        raw_sheet.append(headers)
        for ann in all_annotations:
            best_iou = 0.0
            if ann.model_box:
                doc_boxes_for_img = [d for d in all_doctor_anns if d.image_id == ann.image_id]
                for doc_ann in doc_boxes_for_img:
                    iou = calculate_iou(ann.model_box, doc_ann.doctor_box)
                    if iou > best_iou: best_iou = iou
            
            # --- [修正] 將座標資訊的資料產生邏輯加回 ---
            row = [
                Path(ann.image.original_image.name).name, ann.image.batch.name, ann.image.get_image_type_display(),
                ann.image.get_doctor_diagnosis_display(), ann.id, ann.get_class_label_display(),
                ann.get_source_type_display(), ann.is_deleted,
                f"{ann.model_box['x_center']},{ann.model_box['y_center']},{ann.model_box['width']},{ann.model_box['height']}" if ann.model_box else "N/A",
                f"{ann.doctor_box['x_center']},{ann.doctor_box['y_center']},{ann.doctor_box['width']},{ann.doctor_box['height']}" if ann.doctor_box else "N/A",
                f"{best_iou:.4f}" if best_iou > 0 else "N/A",
                annotation_status.get(ann.id, '-'),
                annotation_details.get(ann.id, {}).get('area', '-'),
                os.path.join(settings.MEDIA_ROOT, ann.image.original_image.name)
            ]
            raw_sheet.append(row)
        self.stdout.write("工作表一：詳細標註審核紀錄... 完成。")

        # --- 3. 彙總統計數據 ---
        doctor_ann_ids = {ann.id for ann in all_doctor_anns}
        for ann in all_doctor_anns:
            label_key = 'polyp' if ann.class_label == 0 else 'tumor'
            stats[f"total_doctor_{label_key}"] += 1
            if annotation_status.get(ann.id) == 'FN (False Negative)':
                stats[f"fn_{label_key}"] += 1

        for ann in all_annotations.filter(source_type=Annotation.SourceTypes.MODEL):
            status = annotation_status.get(ann.id)
            if not status: continue
            
            label_key = 'polyp' if ann.class_label == 0 else 'tumor'
            stats[f"total_model_{label_key}"] += 1

            if 'TP' in status: stats[f"tp_{label_key}"] += 1
            elif 'FP' in status: stats[f"fp_{label_key}"] += 1
            
            if 'Mismatch' in status:
                if label_key == 'polyp': stats['mismatch_polyp_as_tumor'] += 1
                else: stats['mismatch_tumor_as_polyp'] += 1
        
        self.stdout.write("效能指標計算... 完成。")

        # --- 4. 寫入 Performance_Summary 工作表 ---
        summary_sheet = workbook.create_sheet(title="Performance_Summary")
        
        ious_array = np.array(stats['tp_ious']) if stats['tp_ious'] else np.array([])
        summary_data = {
            "分析批次": options['batch_name'] or "全部", "IoU 閾值": options['iou_threshold'],
            "模型標註總數 (瘜肉)": stats['total_model_polyp'], "模型標註總數 (腫瘤)": stats['total_model_tumor'],
            "醫師標註總數 (瘜肉)": stats['total_doctor_polyp'], "醫師標註總數 (腫瘤)": stats['total_doctor_tumor'],
            "匹配框平均 IoU": f"{ious_array.mean():.4f}" if len(ious_array) > 0 else "N/A",
            "匹配框 IoU 中位數": f"{np.median(ious_array):.4f}" if len(ious_array) > 0 else "N/A",
            "匹配框 IoU 標準差": f"{np.std(ious_array):.4f}" if len(ious_array) > 0 else "N/A",
            "高品質匹配比例 (IoU>0.75)": f"{np.sum(ious_array > 0.75) / len(ious_array):.2%}" if len(ious_array) > 0 else "N/A",
        }
        
        def write_block(sheet, start_row, title, data):
            sheet.cell(row=start_row, column=1, value=title).font = Font(bold=True, size=14)
            r = start_row + 1
            for key, value in data.items():
                sheet.cell(row=r, column=1, value=key)
                sheet.cell(row=r, column=2, value=value)
                r += 1
            return r + 1
        
        row_cursor = write_block(summary_sheet, 1, "總體統計", summary_data)
        
        summary_sheet.cell(row=row_cursor, column=1, value="二維混淆矩陣").font = Font(bold=True, size=14)
        summary_sheet.append(["(實際) / (預測)", "預測為瘜肉", "預測為腫瘤", "未檢出 (FN)"])
        summary_sheet.append(["實際為瘜肉", stats['tp_polyp'], stats['mismatch_tumor_as_polyp'], stats['fn_polyp']])
        summary_sheet.append(["實際為腫瘤", stats['mismatch_polyp_as_tumor'], stats['tp_tumor'], stats['fn_tumor']])
        fp_polyp_bg = stats['fp_polyp'] - stats['mismatch_tumor_as_polyp']
        fp_tumor_bg = stats['fp_tumor'] - stats['mismatch_polyp_as_tumor']
        summary_sheet.append(["背景 (FP)", fp_polyp_bg, fp_tumor_bg, "N/A"])
        row_cursor += 5
        
        polyp_p, polyp_r, polyp_f1 = calc_metrics(stats['tp_polyp'], stats['fp_polyp'], stats['fn_polyp'])
        tumor_p, tumor_r, tumor_f1 = calc_metrics(stats['tp_tumor'], stats['fp_tumor'], stats['fn_tumor'])
        kpi_data = {
            "瘜肉 精確率 (Precision)": polyp_p, "瘜肉 召回率 (Recall)": polyp_r, "瘜肉 F1-Score": polyp_f1, "---": "---",
            "腫瘤 精確率 (Precision)": tumor_p, "腫瘤 召回率 (Recall)": tumor_r, "腫瘤 F1-Score": tumor_f1,
        }
        write_block(summary_sheet, row_cursor, "各類別關鍵績效指標 (KPIs)", kpi_data)
        self.stdout.write("工作表二：增強版效能摘要... 完成。")

        # --- 5. [全新] 寫入 Grouped_Summary 工作表 ---
        grouped_sheet = workbook.create_sheet(title="Grouped_Summary")
        grouped_sheet.append(['Group', 'Category', 'TP', 'FP', 'FN', 'Precision', 'Recall', 'F1-Score'])
        
        grouped_stats = defaultdict(lambda: defaultdict(lambda: {'tp': 0, 'fp': 0, 'fn': 0}))
        for ann in all_annotations:
            status = annotation_status.get(ann.id)
            if not status: continue
            
            group_key = ann.image.get_image_type_display()
            label_key = ann.get_class_label_display()

            if 'TP' in status: grouped_stats[group_key][label_key]['tp'] += 1
            elif 'FP' in status: grouped_stats[group_key][label_key]['fp'] += 1
            elif 'FN' in status: grouped_stats[group_key][label_key]['fn'] += 1
        
        for group, categories in sorted(grouped_stats.items()):
            for category, data in sorted(categories.items()):
                tp, fp, fn = data['tp'], data['fp'], data['fn']
                p, r, f1 = calc_metrics(tp, fp, fn)
                grouped_sheet.append([group, category, tp, fp, fn, p, r, f1])

        self.stdout.write("工作表三：分組效能摘要... 完成。")

        # --- 6. 儲存檔案 ---
        try:
            workbook.save(output_file)
            self.stdout.write(self.style.SUCCESS(f"\n報告成功匯出至：{output_file}"))
        except Exception as e:
            raise CommandError(f"儲存 Excel 檔案時發生錯誤: {e}")
