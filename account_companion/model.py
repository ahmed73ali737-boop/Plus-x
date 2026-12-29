"""Local model chooses an approved answer. No external service or account records."""
import re
import threading


def words(text):
    text = re.sub(r'[\u064b-\u065fـ]', '', text.casefold())
    text = re.sub('[أإآ]', 'ا', text).replace('ة', 'ه').replace('ى', 'ي')
    return {re.sub('^(وال|ال)', '', w) for w in re.findall(r'\w+', text)
            if len(w)>1 and w not in ('ما','كيف','اين','من','هل','عن','في','how','the','can','do')}


class Advisor:
    def __init__(self, guide, path=None):
        self.path, self.guide = path, guide
        self.lock = threading.Lock()
        self.llm = None

    def documents(self, language):
        g = self.guide
        if language == 'ar':
            return [
                ('تغيير حجم النص ونوع الخط والمظهر والثيم واللون واللغة',
                 'افتح الإعدادات، ثم اختر نوع الخط وحجم النص والمظهر ولون التمييز. يمكنك تقليل الحركة من اللوحة نفسها.', 'settings'),
                ('نقل ومزامنة إعدادات العرض بين الأجهزة وحفظها بحسابي',
                 'من الحساب والدعم اقرأ نسخة الحساب، ثم اختر تطبيقها أو حفظ مظهرك الحالي. عند تعارض التغييرات أعد القراءة قبل الحفظ.', 'cloud'),
                ('إيقاف الإشعارات والتنبيهات عند انقطاع الشبكة',
                 'افتح الإشعارات وحدد التنبيهات المطلوبة. رسائل التحقق وإشعارات الحساب تتحكم بها إعدادات النظام.', 'alerts'),
                ('تواصل مع الدعم والمساعدة والشات',
                 'افتح الحساب والدعم واختر محادثة الدعم عند توفرها. لا ترسل كلمات مرور أو بيانات الدفع.', 'cloud'),
                (g['topic'][0]+' البدء التسجيل حساب دخول الاشتراك تفعيل الباقات دفع',g['start'][0],'guide'),
                *((q,a,'faq') for q,a in g['faq'])]
        return [
            ('Font size text color appearance theme language','Open Settings to adjust font, size, theme, accent and motion.', 'settings'),
            ('Sync display preferences between devices','Open Account and support. Read the saved copy, then apply it or save your current display.', 'cloud'),
            ('Notifications and alerts','Open Alerts to control site and connection notices.', 'alerts'),
            ('Contact support chat','Open Account and support and choose support chat if available. Never share payment details or passwords.', 'cloud'),
            (g['topic'][1]+' Get started signup billing registration plans', g['start'][1], 'guide'),
            *((pair[1],g['start'][1],'guide') for pair in g['links'])]

    def answer(self, text, language):
        if not self.path:
            raise RuntimeError('Local model not configured')
        query = words(text)
        docs = self.documents(language)
        def score(doc):
            return 3*len(words(doc[0]) & query) + len(words(doc[1]) & query)
        choices = sorted(docs, key=score, reverse=True)[:4]
        # Constrain inference to references. No free-form instructions from a model.
        with self.lock:
            if self.llm is None:
                from llama_cpp import Llama
                self.llm = Llama(model_path=self.path, n_ctx=2048, n_threads=2, verbose=False)
            from llama_cpp import LlamaGrammar
            grammar = LlamaGrammar.from_string('root ::= [01234]', verbose=False)
            prompt = 'Select the closest matching help title for the question. Return 0 if unrelated.\n'
            prompt += '\n'.join(str(i+1)+'. '+d[0][:130] for i,d in enumerate(choices))
            result = self.llm.create_chat_completion(
                messages=[{'role':'system','content':prompt}, {'role':'user','content':text}],
                temperature=0, max_tokens=2, grammar=grammar)
            match = int(result['choices'][0]['message']['content'].strip())
        if score(choices[0]) >= 6 and score(choices[0]) > score(choices[1]):
            match = 1
        if not 0 < match <= len(choices):
            return {'answer': 'لم أجد جوابًا موثّقًا. جرّب دليل الاستخدام.' if language=='ar'
                    else 'No verified answer. Try the roadmap.', 'target':'guide', 'source':self.guide['name'][language=='en']}
        title, answer, target = choices[match-1]
        return dict(answer=answer, source=title, target=target)
