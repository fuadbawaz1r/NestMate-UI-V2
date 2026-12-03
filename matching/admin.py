from django.contrib import admin

from .models import RoommatePair, RoomType, StudentProfile, Swipe


@admin.register(RoomType)
class RoomTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'price', 'has_ac', 'size_note', 'remaining_rooms', 'total_rooms', 'fill_rate')
    list_filter = ('has_ac',)
    search_fields = ('name',)


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ('npm', 'full_name', 'gender', 'faculty', 'angkatan', 'budget_max', 'sleep_schedule', 'status')
    list_filter = ('gender', 'status', 'sleep_schedule', 'faculty', 'angkatan')
    search_fields = ('npm', 'user__username', 'user__first_name', 'user__last_name', 'user__email')
    filter_horizontal = ('acceptable_types',)


@admin.register(Swipe)
class SwipeAdmin(admin.ModelAdmin):
    list_display = ('from_student', 'to_student', 'is_like', 'created_at')
    list_filter = ('is_like',)
    search_fields = ('from_student__npm', 'to_student__npm')


@admin.register(RoommatePair)
class RoommatePairAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'student_a',
        'student_b',
        'score',
        'room_type',
        'status',
        'agree_a',
        'agree_b',
        'room_number',
        'created_at',
    )
    list_filter = ('status', 'room_type')
    search_fields = ('student_a__npm', 'student_b__npm', 'room_number')
