import time
import uuid
# from app import test_execution_db, test_report_db
from app.utils import sys_logger

class ReportGeneration:
    def __init__(self):
        sys_logger.log_system_event("INFO", "报告生成器初始化成功")

    # 根据case_numbers获取执行记录
    @staticmethod
    def _get_execution_records(case_numbers: list) -> list[dict]:
        from app import test_execution_db
        try:
            if not case_numbers:
                sys_logger.log_system_event("WARNING", "获取执行记录失败，case_numbers为空")
                return []
            if len(case_numbers) == 1: # 如果只有一个case_number，则直接获取该case_number的执行记录
                execution_cases = test_execution_db.get_execution_single(case_numbers[0])
                execution_result = [execution_cases[0]]
                sys_logger.log_system_event("DEBUG", f"获取单个case_number的执行记录成功，case_number={case_numbers[0]}")
                return execution_result
            else: # 如果有多个case_number，则获取多个case_number的执行记录
                execution_result = test_execution_db.get_execution_batch(case_numbers)
                sys_logger.log_system_event("DEBUG", f"获取多个case_number的执行记录成功，case_numbers={case_numbers}")
                return execution_result
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"获取执行记录失败，case_numbers={case_numbers}, error={e}")
            return []

    # 生成报告，将报告数据返回前端渲染
    def generate_report(self, case_numbers: list) -> dict and list[dict]:
        from app import test_report_db
        try:
            generated_time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
            report_name = f"来自{generated_time_str}的报告-{str(uuid.uuid4())}"
            execution_result = self._get_execution_records(case_numbers)
            if not execution_result:
                sys_logger.log_system_event("ERROR", f"获取执行记录失败，case_numbers={case_numbers}")
                raise Exception("获取执行记录失败")
            total_cases = len(execution_result)
            passed_cases = 0
            # ====================== FIXED: 创建副本避免字典迭代修改问题 ======================
            for execution_record in list(execution_result):  # 创建列表副本
                if execution_record.get("actual_status") == "True": passed_cases += 1
            failed_cases = total_cases - passed_cases
            pass_rate_float = round(passed_cases / total_cases * 100, 2) if total_cases > 0 else 0
            pass_rate = f"{pass_rate_float}%"
            report_data = {
                "report_name": report_name,
                "total_cases": total_cases,
                "passed_cases": passed_cases,
                "failed_cases": failed_cases,
                "pass_rate": pass_rate
            }
            sys_logger.log_system_event("DEBUG", f"报告字段计算完成，报告数据如下：\n{report_data}")
            last_id = test_report_db.add_report(report_data)
            if not last_id:
                sys_logger.log_system_event("ERROR", f"添加报告至数据库失败，报告名称：{report_name}")
                raise Exception(f"添加报告至数据库失败，报告名称：{report_name}")
            return report_data, execution_result
        except Exception as e:
            sys_logger.log_system_event("ERROR", f"生成报告失败，用例集：{case_numbers}, 异常信息：{e}")
            return {}, []
